"""Verified, project-local NVIDIA DLLs. Only explicit setup may download files."""
import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import sysconfig
import uuid
import zipfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .jobs import safe_tree, write_json

MANIFEST = Path(__file__).with_name('gpu_runtime_manifest.json')
_LOADED = {}
_DLL_NAME = re.compile(r'^[a-zA-Z0-9_.-]+\.dll$')


class CancelledError(RuntimeError):
    """Explicit setup cancellation, distinct from an optional GPU failure."""


def _loaded_module_path(name):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    function = kernel.GetModuleHandleW
    function.argtypes = [ctypes.c_wchar_p]
    function.restype = ctypes.c_void_p
    handle = function(name)
    if handle:
        # Borrow the existing module handle; never unload a module owned by another library.
        return _module_path(type('BorrowedModule', (), {'_handle': handle})())
    return None


def _inside(root, path):
    safe_tree(path)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('CUDA runtime path is outside its data directory.')
    return path


def _paths(data_dir):
    root = Path(data_dir)
    if not root.is_absolute() or (os.name == 'nt' and str(root).startswith('\\\\')):
        raise ValueError('CUDA runtime requires an absolute local data directory.')
    safe_tree(root)
    return root, _inside(root, root / 'runtime' / 'whisper-cuda'), _inside(root, root / 'downloads' / 'whisper-cuda')


def _member(name):
    name = name.replace('\\', '/')
    parts = name.rstrip('/').split('/')
    if not name or '\x00' in name or name.startswith('/') or any(part in ('', '.', '..') or ':' in part for part in parts):
        raise ValueError(f'Unsafe ZIP path: {name!r}')
    return '/'.join(parts)


def _manifest(value=None):
    if value is None:
        if MANIFEST.stat().st_size > 128 * 1024:
            raise ValueError('CUDA manifest is too large.')
        value = json.loads(MANIFEST.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict) or value.get('schema') != 1 or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,120}', value.get('id', '')):
        raise ValueError('Invalid CUDA manifest schema/id.')
    versions, artifacts = value.get('versions'), value.get('artifacts')
    if not isinstance(versions, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in versions.items()):
        raise ValueError('Invalid CUDA runtime versions.')
    if not isinstance(artifacts, list) or not 1 <= len(artifacts) <= 16:
        raise ValueError('Invalid CUDA artifact inventory.')
    names, dlls = set(), set()
    for item in artifacts:
        if not isinstance(item, dict) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,120}', item.get('name', '')) or item['name'].lower() in names:
            raise ValueError('Invalid or duplicate CUDA artifact name.')
        names.add(item['name'].lower())
        url = urlparse(item.get('url', ''))
        if (url.scheme != 'https' or url.hostname != 'developer.download.nvidia.com' or url.port not in (None, 443)
                or url.username or url.password or url.query or url.fragment or not url.path.startswith('/compute/') or not url.path.endswith('.zip')):
            raise ValueError('CUDA archives must use pinned official NVIDIA HTTPS URLs.')
        if type(item.get('bytes')) is not int or not 0 < item['bytes'] <= 8 * 1024 ** 3 or not re.fullmatch(r'[0-9a-f]{64}', item.get('sha256', '')):
            raise ValueError('CUDA archive size/SHA256 is not pinned.')
        selected = item.get('dlls')
        if not isinstance(selected, list) or not selected or len(selected) > 64:
            raise ValueError('Invalid CUDA DLL selection.')
        for name in selected:
            if not isinstance(name, str) or not _DLL_NAME.fullmatch(name) or name.lower() in dlls:
                raise ValueError('Invalid or duplicate CUDA DLL basename.')
            dlls.add(name.lower())
        licenses = item.get('license_members', [])
        if not isinstance(licenses, list) or len(licenses) > 16:
            raise ValueError('Invalid CUDA license inventory.')
        for name in licenses:
            _member(name)
        limit = item.get('max_expanded_bytes', 12 * 1024 ** 3)
        if type(limit) is not int or not 0 < limit <= 32 * 1024 ** 3:
            raise ValueError('Invalid CUDA expanded size bound.')
    order = value.get('load_order')
    if not isinstance(order, list) or len(order) != len(dlls) or not all(isinstance(n, str) for n in order) or {n.lower() for n in order} != dlls:
        raise ValueError('CUDA load_order must contain every selected DLL exactly once.')
    return value


def _manifest_hash(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=128)
def _checksum(path, size, modified, changed, inode):
    checksum = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(block)
    return checksum.hexdigest()


def _file_info(path):
    safe_tree(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'CUDA runtime entry is not a regular file: {path}')
    return {'bytes': info.st_size, 'sha256': _checksum(str(path), info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)}


def status(data_dir, manifest=None):
    """Check local receipts and DLL integrity without writing/loading/downloading."""
    report = {'ready': False, 'status': 'missing', 'path': '', 'detail': 'Chưa có CUDA riêng. Bấm Thiết lập tự động.', 'versions': {}}
    try:
        _, runtime, _ = _paths(data_dir)
        report['path'] = str(runtime)
        manifest = _manifest(manifest)
        report['versions'] = manifest['versions']
        receipt_path = _inside(runtime, runtime / 'receipt.json')
        if not receipt_path.is_file():
            return report
        if receipt_path.stat().st_size > 1024 * 1024:
            raise ValueError('CUDA receipt is too large.')
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        if not isinstance(receipt, dict) or receipt.get('schema') != 1 or receipt.get('manifest_sha256') != _manifest_hash(manifest):
            raise ValueError('CUDA receipt does not match pinned runtime versions.')
        files = receipt.get('files')
        expected = {'bin/' + name for name in manifest['load_order']}
        if not isinstance(files, dict) or len(files) > 128 or not expected.issubset(files):
            raise ValueError('CUDA receipt is missing its DLL inventory.')
        for name, pinned in files.items():
            normalized = _member(name)
            parts = normalized.split('/')
            if len(parts) != 2 or parts[0] not in ('bin', 'licenses') or (parts[0] == 'bin' and name not in expected):
                raise ValueError('CUDA receipt contains an unpinned file.')
            if not isinstance(pinned, dict) or type(pinned.get('bytes')) is not int or pinned['bytes'] <= 0 or not re.fullmatch(r'[0-9a-f]{64}', pinned.get('sha256', '')):
                raise ValueError('Invalid CUDA receipt file hash/size.')
            if _file_info(_inside(runtime, runtime / normalized)) != pinned:
                raise ValueError(f'CUDA file integrity check failed: {name}')
        report.update(ready=True, status='installed', detail=f"CUDA {manifest['versions'].get('cuda', '')} / cuDNN {manifest['versions'].get('cudnn', '')} riêng cho ứng dụng.")
    except (OSError, ValueError, TypeError, KeyError) as error:
        report.update(status='incompatible', detail=str(error))
    return report


def _cancel(cancel):
    if cancel is not None and cancel():
        raise CancelledError('Đã hủy cài đặt CUDA runtime (cancelled).')


def _emit(emit, message):
    if emit:
        emit('info', message)


def _download(item, target, cancel=None):
    request = Request(item['url'], headers={'User-Agent': 'AI-Video-Dubbing/1.0'})
    with urlopen(request, timeout=60) as response:
        final = urlparse(response.geturl())
        if final.scheme != 'https' or final.hostname != 'developer.download.nvidia.com':
            raise ValueError('CUDA download redirected outside official NVIDIA HTTPS hosting.')
        length = response.headers.get('Content-Length')
        if length is not None and int(length) != item['bytes']:
            raise ValueError('CUDA archive Content-Length differs from pinned size.')
        written = 0
        with target.open('xb') as stream:
            while True:
                _cancel(cancel)
                block = response.read(1024 * 1024)
                if not block:
                    break
                written += len(block)
                if written > item['bytes']:
                    raise ValueError('CUDA download exceeds pinned size.')
                stream.write(block)
        if written != item['bytes']:
            raise ValueError('CUDA download is incomplete.')


def _archive(item, cache, download, cancel):
    archive = _inside(cache, cache / (item['name'] + '.zip'))
    expected = {'bytes': item['bytes'], 'sha256': item['sha256']}
    if archive.is_file():
        if _file_info(archive) == expected:
            return archive
        archive.rename(cache / (archive.name + '.invalid-' + uuid.uuid4().hex))
    partial = cache / (archive.name + '.part-' + uuid.uuid4().hex)
    try:
        _cancel(cancel)
        download(item, partial, cancel)
        _cancel(cancel)
        if _file_info(partial) != expected:
            raise ValueError(f"CUDA archive SHA256/size mismatch: {item['name']}")
        partial.replace(archive)
        return archive
    finally:
        if partial.exists():
            _remove_owned(cache, partial, r'[A-Za-z0-9_.-]+\.zip\.part-[0-9a-f]{32}', directory=False)


def _remove_owned(parent, path, pattern, *, directory):
    """Delete only generated names, after validating the entire tree without links."""
    _inside(parent, path)
    if path.parent.resolve() != parent.resolve() or not re.fullmatch(pattern, path.name):
        raise ValueError('Refusing to remove a CUDA path not owned by this installer.')
    if directory:
        if not path.is_dir():
            raise ValueError('CUDA staging path is not a directory.')
        pending = [path]
        while pending:
            current = pending.pop()
            for child in current.iterdir():
                _inside(path, child)
                if child.is_dir():
                    pending.append(child)
                elif not child.is_file():
                    raise ValueError('CUDA staging tree contains a non-regular file.')
        shutil.rmtree(path)
    else:
        if not path.is_file():
            raise ValueError('CUDA partial download is not a regular file.')
        path.unlink()


def _cleanup_abandoned(runtime_parent, cache):
    # The installation lease excludes a live writer; forced shutdown can leave these names.
    for parent, pattern, directory in (
            (runtime_parent, r'\.whisper-cuda-stage-[0-9a-f]{32}', True),
            (cache, r'[A-Za-z0-9_.-]+\.zip\.part-[0-9a-f]{32}', False)):
        for path in parent.iterdir():
            if re.fullmatch(pattern, path.name):
                _remove_owned(parent, path, pattern, directory=directory)


@contextmanager
def _staging(root, runtime_parent):
    stage = _inside(root, runtime_parent / ('.whisper-cuda-stage-' + uuid.uuid4().hex))
    stage.mkdir()
    try:
        yield stage
    finally:
        if stage.exists():
            _remove_owned(runtime_parent, stage, r'\.whisper-cuda-stage-[0-9a-f]{32}', directory=True)


def _extract(archive, stage, item, cancel):
    with zipfile.ZipFile(archive) as source:
        entries = {}
        for info in source.infolist():
            name = _member(info.filename)
            mode = info.external_attr >> 16
            if name.lower() in entries:
                raise ValueError(f'Duplicate ZIP path: {name}')
            if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)) or info.external_attr & 0x400:
                raise ValueError(f'CUDA ZIP contains a link or non-regular file: {name}')
            if info.flag_bits & 1:
                raise ValueError('Encrypted CUDA ZIP members are not supported.')
            entries[name.lower()] = info
        selected = []
        for name in item['dlls']:
            found = [entry for entry in entries.values() if PurePosixPath(entry.filename.replace('\\', '/')).name.lower() == name.lower() and not entry.is_dir()]
            if len(found) != 1:
                raise ValueError(f'CUDA ZIP requires exactly one DLL named {name}.')
            selected.append((found[0], stage / 'bin' / name))
        for name in item.get('license_members', []):
            entry = entries.get(_member(name).lower())
            if entry is None or entry.is_dir():
                raise ValueError(f'Missing CUDA license: {name}')
            selected.append((entry, stage / 'licenses' / (item['name'] + '-' + PurePosixPath(name).name + '.txt')))
        expanded = sum(info.file_size for info, _ in selected)
        if expanded > item.get('max_expanded_bytes', 12 * 1024 ** 3):
            raise ValueError('CUDA archive exceeds its expanded size bound.')
        if shutil.disk_usage(stage).free < expanded + 256 * 1024 ** 2:
            raise OSError('Không đủ dung lượng trống để giải nén CUDA runtime.')
        for info, target in selected:
            _cancel(cancel)
            _inside(stage, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with source.open(info) as reader, target.open('xb') as writer:
                while True:
                    _cancel(cancel)
                    block = reader.read(min(1024 * 1024, info.file_size - written + 1))
                    if not block:
                        break
                    written += len(block)
                    if written > info.file_size:
                        raise ValueError('CUDA ZIP member exceeds declared size.')
                    writer.write(block)
            if written != info.file_size or not written:
                raise ValueError('CUDA ZIP member is empty or incomplete.')


@contextmanager
def _lease(path):
    safe_tree(path)
    with path.open('a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0')
            stream.flush()
        try:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError('CUDA runtime đang được cài bởi một tiến trình khác.') from error
        yield


def install(data_dir, emit=None, cancel=None, manifest=None, download=None):
    """Explicit setup only. Validate a complete staged bundle before replacing it."""
    manifest = _manifest(manifest)
    root, runtime, cache = _paths(data_dir)
    _cancel(cancel)
    runtime.parent.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    with _lease(runtime.parent / '.whisper-cuda.install.lock'):
        _cleanup_abandoned(runtime.parent, cache)
        if status(root, manifest)['ready']:
            _emit(emit, 'CUDA runtime riêng đã sẵn sàng, dùng lại bản đã xác minh.')
            return runtime
        with _staging(root, runtime.parent) as stage:
            return _install_staged(root, runtime, cache, stage, manifest, emit, cancel, download)


def _install_staged(root, runtime, cache, stage, manifest, emit, cancel, download):
    for index, item in enumerate(manifest['artifacts'], 1):
        _cancel(cancel)
        _emit(emit, f"CUDA {index}/{len(manifest['artifacts'])}: tải và xác minh {item['name']} ({item['bytes'] / 1024 ** 2:.1f} MB).")
        archive = _archive(item, cache, download or _download, cancel)
        _emit(emit, f"CUDA {index}/{len(manifest['artifacts'])}: giải nén {item['name']}.")
        _extract(archive, stage, item, cancel)
    files = {str(path.relative_to(stage)).replace('\\', '/'): _file_info(path)
             for directory in ('bin', 'licenses') for path in (stage / directory).glob('*')}
    write_json(stage / 'receipt.json', {'schema': 1, 'manifest_sha256': _manifest_hash(manifest), 'files': files})
    _cancel(cancel)
    backup, promoted = None, False
    try:
        if runtime.exists():
            backup = runtime.with_name(runtime.name + '.backup-' + uuid.uuid4().hex)
            runtime.rename(backup)
        stage.rename(runtime)
        promoted = True
        checked = status(root, manifest)
        if not checked['ready']:
            raise ValueError(checked['detail'])
    except BaseException:
        if promoted and runtime.exists():
            runtime.rename(runtime.with_name('.whisper-cuda.failed-' + uuid.uuid4().hex))
        if backup is not None:
            backup.rename(runtime)
        raise
    _emit(emit, f'CUDA runtime riêng đã sẵn sàng: {runtime}')
    return runtime


def _windows_x64():
    # Windows portable Python may not receive PROCESSOR_ARCHITECTURE; machine() is then empty.
    compiled_x64 = sysconfig.get_platform().lower() == 'win-amd64'
    return os.name == 'nt' and ctypes.sizeof(ctypes.c_void_p) == 8 and (compiled_x64 or platform.machine().lower() in ('amd64', 'x86_64'))


def _module_path(library):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    function = kernel.GetModuleFileNameW
    function.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong]
    function.restype = ctypes.c_ulong
    buffer = ctypes.create_unicode_buffer(32768)
    length = function(library._handle, buffer, len(buffer))
    if not length or length >= len(buffer):
        raise OSError('Cannot verify the loaded CUDA DLL module path.')
    return buffer.value


def load(data_dir, manifest=None):
    """Load verified absolute DLL paths and retain their process-local search scope."""
    if not _windows_x64():
        raise RuntimeError('CUDA runtime riêng hiện hỗ trợ Windows x64.')
    manifest = _manifest(manifest)
    _, runtime, _ = _paths(data_dir)
    checked = status(data_dir, manifest)
    if not checked['ready']:
        raise RuntimeError(checked['detail'])
    key = (str(runtime.resolve()), _manifest_hash(manifest))
    if key in _LOADED:
        return _LOADED[key]
    for name in manifest['load_order']:
        previous = _loaded_module_path(name)
        if previous is not None and os.path.normcase(str(Path(previous).resolve())) != os.path.normcase(str((runtime / 'bin' / name).resolve())):
            raise RuntimeError(f'CUDA DLL conflict outside the application runtime: {name}. Restart the application.')
    search = os.add_dll_directory(str(runtime / 'bin'))
    libraries = []
    try:
        for name in manifest['load_order']:
            expected = runtime / 'bin' / name
            # Only this DLL's directory, explicitly registered directories and Windows system DLLs.
            library = ctypes.WinDLL(str(expected), winmode=0x100 | 0x400 | 0x800)
            actual = Path(_module_path(library))
            if os.path.normcase(str(actual.resolve())) != os.path.normcase(str(expected.resolve())):
                raise RuntimeError(f'CUDA DLL conflict outside the application runtime: {name}. Restart the application.')
            libraries.append(library)
    except BaseException:
        search.close()
        raise
    handles = (search, *libraries)
    _LOADED[key] = handles
    return handles


def probe_gpu(data_dir):
    """Use the NVIDIA driver for enumeration; never download during discovery."""
    try:
        if status(data_dir)['ready']:
            load(data_dir)
        import ctranslate2
        count = ctranslate2.get_cuda_device_count()
        if count and 'float16' not in ctranslate2.get_supported_compute_types('cuda'):
            return 0, 'GPU NVIDIA không hỗ trợ float16 cần thiết cho Whisper GPU; dùng CPU.'
        return count, '' if count else 'Không phát hiện GPU NVIDIA CUDA hoặc driver phù hợp.'
    except Exception as error:
        return 0, str(error)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--mode', choices=('auto', 'cpu', 'gpu'), default='auto')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--cancel-path')
    args = parser.parse_args(argv)
    def event(kind, **values):
        print(json.dumps({'type': kind, **values}, ensure_ascii=False), flush=True)
    try:
        root, _, _ = _paths(args.data_dir)
        if args.mode == 'cpu':
            event('gpu_runtime', ready=False, status='skipped', detail='Chế độ CPU: không cần tải CUDA runtime.')
            return 0
        if args.check:
            checked = status(root)
            event('gpu_runtime', **checked)
            return 0 if checked['ready'] else 1
        count, reason = probe_gpu(root)
        if not count:
            event('error' if args.mode == 'gpu' else 'warning', message=reason)
            return 1 if args.mode == 'gpu' else 0
        cancel = None
        if args.cancel_path:
            cancel_path = Path(args.cancel_path)
            _inside(root / 'cancel', cancel_path)
            if cancel_path.parent.resolve() != (root / 'cancel').resolve():
                raise ValueError('CUDA cancel path must be inside the application cancel directory.')
            cancel = cancel_path.exists
        install(root, emit=lambda level, message: event('log', level=level, message=message), cancel=cancel)
        load(root)
        event('gpu_runtime', **status(root))
        return 0
    except CancelledError as error:
        event('cancelled', message=str(error))
        return 130
    except Exception as error:
        event('error' if args.mode == 'gpu' else 'warning', message=str(error))
        return 1 if args.mode == 'gpu' else 0


if __name__ == '__main__':
    raise SystemExit(main())
