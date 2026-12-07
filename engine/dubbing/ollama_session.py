"""Request-scoped Hy-MT metadata and residency. Daemon ownership stays separate."""

import ctypes
import os
import re
import socket
import time
from ctypes import wintypes

from . import perf_trace
from .jobs import digest


class TranslationSessionInvalidated(RuntimeError):
    pass


def listener_identity(endpoint):
    """Windows loopback listener generation (PID and process creation time)."""
    if os.name != 'nt':
        return None
    host, port = endpoint
    address = int.from_bytes(socket.inet_aton(host), 'little')
    read = ctypes.windll.iphlpapi.GetExtendedTcpTable
    size = wintypes.DWORD(0)
    read(None, ctypes.byref(size), False, 2, 3, 0)  # IPv4 listener owner PIDs.
    for _ in range(3):
        if not 4 <= size.value <= 1024 * 1024:
            return None
        table = (ctypes.c_uint32 * ((size.value + 3) // 4))()
        result = read(table, ctypes.byref(size), False, 2, 3, 0)
        if result == 122:  # The table grew between calls.
            continue
        if result or table[0] > (len(table)-1)//6:
            return None
        for index in range(1, 1+6*table[0], 6):
            local, local_port, pid = table[index+1], table[index+2], table[index+5]
            if local in (0, address) and socket.ntohs(local_port & 0xffff) == port:
                created = _process_creation_time(pid)
                return (pid, created) if created is not None else None
        return None
    return None


def _process_creation_time(pid):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, *(ctypes.POINTER(wintypes.FILETIME),)*4)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    times = [wintypes.FILETIME() for _ in range(4)]
    try:
        if kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            return int(times[0].dwHighDateTime) << 32 | int(times[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)
    return None


def verified_digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


class TranslationSession:
    """Share verified model metadata across calls and close one exclusive lease."""

    def __init__(self, settings, options, *, exclusive_guard=None):
        self.settings, self.options = settings, options
        self.exclusive_guard = exclusive_guard
        self.closed = False
        self._binding = None
        self._identity = None
        self._needs_refresh = False
        self._expires = None
        self._chat_count = 0
        self._can_release = False
        self._exclusive = False
        self._uncertain = False
        self._invalidated = False
        self.runtime_version = None

    def _current_binding(self):
        from . import providers

        endpoint = providers.ollama_endpoint(self.settings)
        return (endpoint, listener_identity(endpoint), providers.device_mode(self.settings, 'translation'),
                digest(providers.translation_identity(self.settings, resolve_model=False), self.options))

    def _reject(self):
        if not self._invalidated:
            self._invalidated = True
            perf_trace.count('translation.session_invalidated')
        raise TranslationSessionInvalidated('Ollama hoặc model dịch đã thay đổi. Kết quả đã lưu được giữ nguyên. Hãy mở lại tác vụ.')

    def _check_binding(self):
        if self.closed:
            raise RuntimeError('Phiên dịch Ollama đã đóng.')
        if self._invalidated:
            self._reject()
        current = self._current_binding()
        if self._binding is None:
            self._binding = current
        elif current != self._binding:
            self._reject()

    def _refresh(self):
        from . import providers

        current = providers.translation_identity(self.settings)
        self._check_binding()
        if self._identity is not None and current.get('digest') != self._identity['digest']:
            self._reject()
        self._needs_refresh = False
        if verified_digest(current.get('digest')):
            self._identity = current
        return current

    def identity(self):
        self._check_binding()
        if self._identity is not None and self._binding[1] is not None and not self._needs_refresh and (
                self._expires is None or time.monotonic() < self._expires):
            perf_trace.count('translation.session_metadata_hit')
            return dict(self._identity)
        return dict(self._refresh())

    @property
    def verified(self):
        return self._identity is not None

    def _running_models(self):
        from . import providers

        models = providers.ollama_request('/api/ps', settings=self.settings).get('models')
        if not isinstance(models, list) or any(not isinstance(item, dict) for item in models):
            self._reject()
        return models

    def before_chat(self, payload):
        from . import providers

        self._check_binding()
        if self._needs_refresh or (self._expires is not None and time.monotonic() >= self._expires):
            self._refresh()
        if self._identity is None:
            self._reject()
        if self._chat_count == 0:
            version = providers.ollama_request('/api/version', settings=self.settings).get('version')
            if not isinstance(version, str) or not version:
                self._reject()
            self.runtime_version = version
            self._exclusive = self.exclusive_guard is not None and self.exclusive_guard()
            if self._exclusive:
                name, model_digest = self._identity['model'], self._identity['digest']
                self._can_release = not any((row.get('name') or row.get('model')) == name
                                            or row.get('digest') == model_digest for row in self._running_models())
        else:
            perf_trace.count('translation.session_reuse')
        self._check_binding()
        self._chat_count += 1
        # Leave shared models to their bounded TTL. Keep the established hold in a private phase.
        return payload if self._exclusive else dict(payload, keep_alive='10s')

    def request_failed(self, *, uncertain):
        self._needs_refresh = True
        self._uncertain |= uncertain

    def verify_response(self, reply=None):
        if self._identity is None:
            return
        self._check_binding()
        current = self._refresh()  # Recheck the tag even if the old runner is still resident.
        name = current['model']
        if reply is None:
            # The known repeat-abort response is only a diagnostic receipt.
            return
        models = self._running_models()
        model = next((item for item in models if (item.get('name') or item.get('model')) == name), None)
        self._check_binding()
        if reply.get('model') != name or model is None or model.get('digest') != current.get('digest'):
            self._reject()
        in_vram = isinstance(model.get('size_vram'), int) and model['size_vram'] > 0
        if self._binding[2] == 'gpu' and not in_vram:
            self._needs_refresh = True
            raise RuntimeError('Ollama không xác nhận model chạy trên GPU. Kiểm tra driver và VRAM.')
        perf_trace.count('translation.session_effective.' + ('gpu' if in_vram else 'cpu'))
        self._expires = time.monotonic() + (45 if self._exclusive else 10)

    def close(self):
        from . import providers

        if self.closed:
            return
        self.closed = True
        if not self._chat_count:
            return
        try:
            if (self._can_release and not self._uncertain and not self._invalidated
                    and self.exclusive_guard() and self._current_binding() == self._binding):
                name, model_digest = self._identity['model'], self._identity['digest']
                models = self._running_models()
                if any((row.get('name') or row.get('model')) == name and row.get('digest') == model_digest for row in models):
                    if providers.translation_identity(self.settings).get('digest') != model_digest:
                        return
                    perf_trace.count('translation.session_unload')
                    providers.ollama_request('/api/generate', {'model': name, 'keep_alive': 0, 'stream': False},
                                             settings=self.settings)
        except Exception:
            perf_trace.count('translation.session_release_error')
        finally:
            perf_trace.count('translation.session_close')
            perf_trace.mark('translation.last_session_close')
