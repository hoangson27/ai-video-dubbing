"""Own a lazy VieNeu ONNX/CPU instance for a single Engine request."""

import re
from importlib import metadata
from pathlib import Path

from . import perf_trace, providers
from .jobs import fingerprint


def _file_state(path):
    try:
        return fingerprint(path)
    except FileNotFoundError:
        return None


def _binding(settings, data_dir, signature):
    directory = providers.tts_model_path(settings, data_dir).resolve()
    codec = directory / 'hub' / ('models--' + providers.ONNX_CODEC_REPO.replace('/', '--'))
    try:
        revision = (codec / 'refs' / 'main').read_text(encoding='utf-8').strip()
    except FileNotFoundError:
        revision = ''
    codec_files = (
        [_file_state(codec / 'snapshots' / revision / name) for name in providers.TTS_CODEC_FILES]
        if re.fullmatch(r'[0-9a-f]{40}', revision) else []
    )
    try:
        sdk = metadata.distribution('vieneu')
        sdk_version = sdk.version
        asset = _file_state(Path(sdk.locate_file('vieneu/assets/voices_v3_turbo.json')))
        runtime = metadata.version('onnxruntime')
    except metadata.PackageNotFoundError:
        sdk_version, asset, runtime = None, None, None
    return ('v3turbo', 'onnx', 'cpu', directory, signature, revision, codec_files, sdk_version, asset, runtime)


class VieNeuCpuSession:
    def __init__(self, settings, data_dir, emit):
        self.settings = settings
        self.data_dir = data_dir
        self.emit = emit
        self._identity = None
        self._speech = None
        self._closed = False

    def borrow(self, signature):
        if self._closed:
            raise RuntimeError('Phiên VieNeu CPU đã đóng.')
        identity = _binding(self.settings, self.data_dir, signature)
        if self._identity != identity:
            self._release()
            self._identity = identity
        return self

    def synthesize(self, text, voice, destination):
        if self._closed or self._identity is None:
            raise RuntimeError('Phiên VieNeu CPU chưa được mượn hoặc đã đóng.')
        try:
            if self._speech is None:
                self._speech = providers.VieNeuSpeech(self.settings, self.data_dir, self.emit)
            else:
                perf_trace.count('tts.session_reuse')
            self._speech.synthesize(text, voice, destination)
        except Exception:
            self._release()
            raise

    def _release(self):
        speech, self._speech = self._speech, None
        if speech is None:
            return
        try:
            close = getattr(speech, 'close', None)
            if close is not None:
                close()
        except Exception:
            perf_trace.count('tts.session_release_error')
        finally:
            perf_trace.count('tts.session_release')
            perf_trace.mark('tts.last_session_release')

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._release()
