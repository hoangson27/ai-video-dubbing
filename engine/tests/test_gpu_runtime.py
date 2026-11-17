import copy
import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dubbing import gpu_runtime


class LocalGpuRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dlls = {'first.dll': b'verified first CUDA DLL', 'second.dll': b'verified second CUDA DLL'}
        self.archive = self.zip_bytes({f'vendor/bin/{name}': value for name, value in self.dlls.items()})
        self.manifest = {
            'schema': 1, 'id': 'fixture-cuda12-cudnn9', 'versions': {'cuda': '12.fixture', 'cudnn': '9.fixture'},
            'artifacts': [{'name': 'libraries', 'url': 'https://developer.download.nvidia.com/compute/fixture.zip',
                           'bytes': len(self.archive), 'sha256': hashlib.sha256(self.archive).hexdigest(),
                           'dlls': list(self.dlls)}],
            'load_order': list(self.dlls),
        }
        self.downloads = []

    @staticmethod
    def zip_bytes(entries):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            for name, contents in entries.items():
                archive.writestr(name, contents)
        return stream.getvalue()

    def download(self, item, target, cancel=None):
        self.downloads.append(item['url'])
        target.write_bytes(self.archive)

    def provision(self, **kwargs):
        return gpu_runtime.install(self.root, manifest=self.manifest, download=self.download, **kwargs)

    def test_verified_install_is_ready_reused_and_corruption_is_detected(self):
        installed = self.provision()
        report = gpu_runtime.status(self.root, self.manifest)
        self.assertTrue(report['ready'], report['detail'])
        self.assertEqual(report['versions']['cuda'], '12.fixture')
        self.assertEqual((installed / 'bin' / 'first.dll').read_bytes(), self.dlls['first.dll'])
        self.assertEqual(self.provision(), installed)
        self.assertEqual(len(self.downloads), 1)
        library = installed / 'bin' / 'first.dll'
        library.write_bytes(b'x' * len(self.dlls['first.dll']))
        self.assertFalse(gpu_runtime.status(self.root, self.manifest)['ready'])

    def test_readonly_missing_check_does_not_write_or_download(self):
        missing = self.root / 'new-profile'
        report = gpu_runtime.status(missing, self.manifest)
        self.assertFalse(report['ready'])
        self.assertFalse(missing.exists())

    def test_bad_cache_and_partial_download_are_not_reused(self):
        cache = self.root / 'downloads' / 'whisper-cuda'
        cache.mkdir(parents=True)
        (cache / 'libraries.zip').write_bytes(b'partial old download')
        installed = self.provision()
        self.assertEqual(len(self.downloads), 1)
        self.assertTrue(gpu_runtime.status(self.root, self.manifest)['ready'])
        self.assertEqual((installed / 'bin' / 'second.dll').read_bytes(), self.dlls['second.dll'])

    def test_failed_download_removes_owned_partials_and_retry_cleans_abandoned_stages(self):
        cache = self.root / 'downloads' / 'whisper-cuda'
        runtime_parent = self.root / 'runtime'
        cache.mkdir(parents=True)
        runtime_parent.mkdir()
        stale_part = cache / ('libraries.zip.part-' + 'a' * 32)
        stale_part.write_bytes(b'abandoned old download')
        stale_stage = runtime_parent / ('.whisper-cuda-stage-' + 'b' * 32)
        stale_stage.mkdir()
        (stale_stage / 'old.dll').write_bytes(b'abandoned extraction')
        user_file = cache / 'notes.zip.part-not-a-uuid'
        user_file.write_text('keep this')
        backup = runtime_parent / ('whisper-cuda.backup-' + 'c' * 32)
        backup.mkdir()
        (backup / 'keep.dll').write_bytes(b'old verified bundle')

        def fail(item, target, cancel):
            target.write_bytes(b'incomplete new archive')
            raise ConnectionError('fixture disconnected')
        with self.assertRaises(ConnectionError):
            gpu_runtime.install(self.root, manifest=self.manifest, download=fail)
        self.assertFalse(stale_part.exists())
        self.assertFalse(stale_stage.exists())
        self.assertEqual(list(cache.glob('*.part-' + '?' * 32)), [])
        self.assertEqual(list(runtime_parent.glob('.whisper-cuda-stage-*')), [])
        self.assertEqual(user_file.read_text(), 'keep this')
        self.assertEqual((backup / 'keep.dll').read_bytes(), b'old verified bundle')
        self.provision()
        self.assertTrue(gpu_runtime.status(self.root, self.manifest)['ready'])

    def test_gpu_without_float16_support_is_skipped_before_download(self):
        backend = SimpleNamespace(get_cuda_device_count=lambda: 1, get_supported_compute_types=lambda device: {'float32'})
        with patch.dict('sys.modules', {'ctranslate2': backend}):
            count, reason = gpu_runtime.probe_gpu(self.root)
        self.assertEqual(count, 0)
        self.assertIn('float16', reason)

    def test_failed_update_does_not_replace_previous_tools(self):
        installed = self.provision()
        changed = copy.deepcopy(self.manifest)
        changed['id'] = 'next-runtime'
        changed['artifacts'][0]['sha256'] = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'SHA|hash'):
            gpu_runtime.install(self.root, manifest=changed, download=self.download)
        self.assertEqual((installed / 'bin' / 'first.dll').read_bytes(), self.dlls['first.dll'])
        self.assertTrue(gpu_runtime.status(self.root, self.manifest)['ready'])

    def test_atomic_promotion_rolls_back_when_new_directory_cannot_be_moved(self):
        installed = self.provision()
        changed = copy.deepcopy(self.manifest)
        changed['id'] = 'next-runtime'
        rename = Path.rename

        def fail_stage(source, target):
            if source.name.startswith('.whisper-cuda-stage-'):
                raise PermissionError('fixture promotion lock')
            return rename(source, target)

        with patch.object(Path, 'rename', fail_stage), self.assertRaisesRegex(PermissionError, 'promotion lock'):
            gpu_runtime.install(self.root, manifest=changed, download=self.download)
        self.assertTrue(gpu_runtime.status(self.root, self.manifest)['ready'])
        self.assertEqual((installed / 'bin' / 'first.dll').read_bytes(), self.dlls['first.dll'])

    def test_unsafe_archive_paths_and_duplicate_dll_names_are_rejected(self):
        for extra in ('../outside.dll', '/absolute.dll', 'C:/drive.dll', 'vendor/bad:name.dll', 'vendor/../../escape.dll', 'another/first.dll'):
            with self.subTest(extra=extra):
                self.archive = self.zip_bytes({'vendor/first.dll': b'first', 'vendor/second.dll': b'second', extra: b'bad'})
                item = self.manifest['artifacts'][0]
                item.update(bytes=len(self.archive), sha256=hashlib.sha256(self.archive).hexdigest())
                with self.assertRaises(ValueError):
                    self.provision()
        self.assertFalse((self.root.parent / 'outside.dll').exists())

    def test_archive_symlink_is_rejected_even_when_not_selected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr('vendor/first.dll', b'first')
            archive.writestr('vendor/second.dll', b'second')
            link = zipfile.ZipInfo('vendor/link')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, '../outside')
        self.archive = stream.getvalue()
        self.manifest['artifacts'][0].update(bytes=len(self.archive), sha256=hashlib.sha256(self.archive).hexdigest())
        with self.assertRaisesRegex(ValueError, 'link|regular'):
            self.provision()

    def test_malformed_receipts_and_changed_manifest_are_not_ready(self):
        installed = self.provision()
        receipt = installed / 'receipt.json'
        good = json.loads(receipt.read_text())
        for invalid in ([], {}, dict(good, files=[]), dict(good, files={'../escape.dll': {'sha256': 'a' * 64, 'bytes': 1}})):
            receipt.write_text(json.dumps(invalid))
            self.assertFalse(gpu_runtime.status(self.root, self.manifest)['ready'])
        receipt.write_text(json.dumps(good))
        changed = copy.deepcopy(self.manifest)
        changed['id'] = 'other-pins'
        self.assertFalse(gpu_runtime.status(self.root, changed)['ready'])

    def test_existing_model_path_links_are_rejected(self):
        outside = self.root / 'outside'
        outside.mkdir()
        target = self.root / 'runtime'
        try:
            target.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Creating directory links is not allowed by this host')
        with self.assertRaises(ValueError):
            self.provision()
        self.assertFalse(list(outside.iterdir()))

    def test_loader_uses_only_verified_absolute_dll_paths_and_keeps_handles(self):
        installed = self.provision()
        loaded = []
        search_handle = SimpleNamespace(close=Mock())
        def library(path, **kwargs):
            loaded.append(path)
            return SimpleNamespace(path=path, _handle=len(loaded))
        before = os.environ.get('PATH')
        with patch.object(gpu_runtime, '_windows_x64', return_value=True), \
             patch.object(gpu_runtime, '_loaded_module_path', return_value=None), \
             patch.object(gpu_runtime.os, 'add_dll_directory', return_value=search_handle), \
             patch.object(gpu_runtime.ctypes, 'WinDLL', side_effect=library), \
             patch.object(gpu_runtime, '_module_path', side_effect=lambda handle: handle.path):
            handles = gpu_runtime.load(self.root, self.manifest)
            self.assertEqual(gpu_runtime.load(self.root, self.manifest), handles)
        self.assertEqual(loaded, [str(installed / 'bin' / name) for name in self.manifest['load_order']])
        self.assertEqual(os.environ.get('PATH'), before)
        self.assertFalse(search_handle.close.called)

    def test_loader_rejects_an_already_loaded_foreign_library(self):
        self.provision()
        search = SimpleNamespace(close=Mock())
        with patch.object(gpu_runtime, '_windows_x64', return_value=True), \
             patch.object(gpu_runtime, '_loaded_module_path', return_value=None), \
             patch.object(gpu_runtime.os, 'add_dll_directory', return_value=search), \
             patch.object(gpu_runtime.ctypes, 'WinDLL', return_value=SimpleNamespace(_handle=4)), \
             patch.object(gpu_runtime, '_module_path', return_value=str(self.root / 'foreign.dll')):
            with self.assertRaisesRegex(RuntimeError, 'conflict|outside|Restart'):
                gpu_runtime.load(self.root, self.manifest)
        self.assertTrue(search.close.called)

    def test_loader_rejects_foreign_dependency_before_loading_any_library(self):
        self.provision()
        with patch.object(gpu_runtime, '_windows_x64', return_value=True), \
             patch.object(gpu_runtime, '_loaded_module_path', return_value=str(self.root / 'foreign.dll')), \
             patch.object(gpu_runtime.os, 'add_dll_directory') as search, \
             patch.object(gpu_runtime.ctypes, 'WinDLL') as library, \
             patch.object(gpu_runtime, '_module_path', return_value=str(self.root / 'runtime' / 'whisper-cuda' / 'bin' / 'first.dll')):
            with self.assertRaisesRegex(RuntimeError, 'conflict|outside|Restart'):
                gpu_runtime.load(self.root, self.manifest)
        search.assert_not_called()
        library.assert_not_called()

    def test_cli_check_is_readonly_and_cancellation_is_not_reported_as_success(self):
        missing = self.root / 'new-profile'
        with patch.object(gpu_runtime, 'probe_gpu', side_effect=AssertionError('check must not probe')), \
             patch.object(gpu_runtime, 'install', side_effect=AssertionError('check must not install')), \
             patch('builtins.print'):
            self.assertEqual(gpu_runtime.main(['--data-dir', str(missing), '--check']), 1)
        self.assertFalse(missing.exists())
        with patch.object(gpu_runtime, 'probe_gpu', return_value=(1, '')), \
             patch.object(gpu_runtime, 'install', side_effect=gpu_runtime.CancelledError('cancelled')), \
             patch('builtins.print'):
            self.assertEqual(gpu_runtime.main(['--data-dir', str(self.root), '--mode', 'auto']), 130)

    def test_cpu_and_no_gpu_cli_do_not_install(self):
        with patch.object(gpu_runtime, 'install', side_effect=AssertionError('must not install')), \
             patch.object(gpu_runtime, 'probe_gpu', return_value=(0, 'No NVIDIA GPU')), \
             patch('builtins.print'):
            self.assertEqual(gpu_runtime.main(['--data-dir', str(self.root), '--mode', 'cpu']), 0)
            self.assertEqual(gpu_runtime.main(['--data-dir', str(self.root), '--mode', 'auto']), 0)
            self.assertEqual(gpu_runtime.main(['--data-dir', str(self.root), '--mode', 'gpu']), 1)

    def test_cancellation_stops_before_runtime_mutation(self):
        with self.assertRaisesRegex(RuntimeError, 'hủy|cancel'):
            self.provision(cancel=lambda: True)
        self.assertFalse((self.root / 'runtime').exists())

    def test_portable_windows_python_uses_compiled_amd64_when_machine_is_empty(self):
        with patch.object(gpu_runtime.os, 'name', 'nt'), \
             patch.object(gpu_runtime.platform, 'machine', return_value=''), \
             patch('sysconfig.get_platform', return_value='win-amd64'), \
             patch.object(gpu_runtime.ctypes, 'sizeof', return_value=8):
            self.assertTrue(gpu_runtime._windows_x64())

    def test_manifest_rejects_nonofficial_urls_and_invalid_load_order(self):
        for mutation in ('url', 'load_order'):
            manifest = copy.deepcopy(self.manifest)
            if mutation == 'url': manifest['artifacts'][0]['url'] = 'https://example.com/library.zip'
            else: manifest['load_order'] = ['missing.dll']
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                gpu_runtime.install(self.root, manifest=manifest, download=self.download)
