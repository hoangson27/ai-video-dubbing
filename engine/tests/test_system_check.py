import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dubbing import providers, system_check


class SystemCheckTests(unittest.TestCase):
    def test_whisper_catalog_uses_names_exposed_by_the_installed_library(self):
        runtime = SimpleNamespace(available_models=lambda: ['base.en', 'distil-large-v3.5'])
        with patch.dict('sys.modules', {'faster_whisper': runtime}):
            report = self._device_check({'whisper_model': 'base.en'}, full_report=True)
        self.assertEqual(report['model_choices']['whisper'], ['base.en', 'distil-large-v3.5'])

    def test_missing_local_gpu_runtime_is_an_optional_setup_target_in_auto(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(system_check, 'whisper_cuda', return_value=(1, 'Thiếu runtime GPU')), \
             patch.object(system_check, 'whisper_gpu_runtime_status', return_value={'ready': False, 'status': 'missing', 'detail': 'Chạy Setup', 'path': ''}, create=True), \
             patch.object(providers, 'ollama_models', return_value=[]):
            report = system_check.check({'asr_device': 'auto', 'tts_device': 'cpu'}, Path(temp))
        rows = {item['name']: item for item in report['checks']}
        self.assertIn('Whisper GPU runtime', rows)
        self.assertFalse(rows['Whisper GPU runtime']['required'])
        self.assertEqual(rows['Whisper GPU runtime']['status'], 'missing')

    def test_forced_cpu_does_not_load_gpu_runtime(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(system_check, 'whisper_cuda', side_effect=AssertionError('CPU must not load GPU libraries')), \
             patch.object(providers, 'ollama_models', return_value=[]):
            report = system_check.check({'asr_device': 'cpu', 'tts_device': 'cpu'}, Path(temp))
        rows = {item['name']: item for item in report['checks']}
        self.assertEqual(rows['Whisper CUDA']['status'], 'installed')

    def _device_check(self, settings, detector_status=None, full_report=False):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as patches:
            data = Path(temp)
            for target, name, value in (
                (system_check, "_package", ("installed", "fixture")),
                (system_check, "_inventory", {"cuda_devices": 0}),
                (system_check, "_command", "ffmpeg version fixture"),
                (system_check, "resolve_tool", "fixture"),
                (system_check, "whisper_cuda", (0, "CUDA unavailable")),
                (providers, "whisper_weights", data / settings.get("whisper_model", 'large-v3-turbo')),
                (providers, "tts_gpu_weights", data),
                (providers, "tts_cpu_weights", None),
                (providers, "tts_cuda", "TTS CUDA unavailable"),
                (providers, "list_tts_voices", [{"id": "voice", "label": "Voice"}]),
                (providers, "ollama_models", [{"name": providers.OLLAMA_DEFAULT_MODEL, "size": 10}]),
            ):
                patches.enter_context(patch.object(target, name, return_value=value))
            if detector_status is not None:
                patches.enter_context(patch.object(system_check, '_package', side_effect=lambda distribution, *_:
                    (detector_status, 'Chạy Thiết lập tự động.') if distribution == 'lingua-language-detector'
                    else ('installed', 'fixture')))
            if full_report:
                patches.enter_context(patch.object(system_check.sys, 'version_info', (3, 11)))
                patches.enter_context(patch.object(system_check.sys, 'prefix', str(data / 'venv')))
                patches.enter_context(patch.object(system_check.sys, 'base_prefix', str(data / 'runtime')))
                patches.enter_context(patch.object(system_check.struct, 'calcsize', return_value=8))
                patches.enter_context(patch.object(system_check, 'resolve_tool', side_effect=lambda _, name: name))
                patches.enter_context(patch.object(system_check, '_command', side_effect=lambda args: f'{args[0]} version fixture'))
            report = system_check.check(settings, data)
            return report if full_report else {item["name"]: item for item in report["checks"]}

    def test_language_detector_status_remains_visible_without_blocking_readiness(self):
        for status in ('installed', 'missing', 'incompatible'):
            with self.subTest(status=status):
                report = self._device_check({'asr_device': 'cpu', 'tts_device': 'cpu'}, detector_status=status, full_report=True)
                checks = {item['name']: item for item in report['checks']}
                self.assertIn('lingua-language-detector', checks)
                self.assertEqual(checks['lingua-language-detector']['status'], status)
                self.assertFalse(checks['lingua-language-detector'].get('required', True))
                self.assertTrue(report['ready'])
                self.assertTrue(checks['numpy'].get('required', True))
                if status != 'installed':
                    self.assertIn('Thiết lập', checks['lingua-language-detector']['detail'])

    def test_independent_cpu_devices_override_global_gpu_diagnostics(self):
        checks = self._device_check({
            "hardware_mode": "gpu", "asr_device": "cpu", "translation_device": "cpu", "tts_device": "cpu",
        })
        self.assertEqual(checks["Whisper CUDA"]["status"], "installed")
        self.assertNotIn("VieNeu-TTS CUDA", checks)
        self.assertIn("ONNX/CPU", checks["VieNeu-TTS model"]["detail"])
        self.assertIn("CPU", checks["Qwen"]["detail"])

    def test_independent_gpu_devices_override_global_cpu_diagnostics(self):
        checks = self._device_check({
            "hardware_mode": "cpu", "asr_device": "gpu", "translation_device": "gpu", "tts_device": "gpu",
        })
        self.assertEqual(checks["Whisper CUDA"]["status"], "incompatible")
        self.assertEqual(checks["VieNeu-TTS CUDA"]["status"], "incompatible")
        self.assertIn("GPU", checks["Qwen"]["detail"])

    def test_invalid_stage_device_is_reported_instead_of_crashing(self):
        checks = self._device_check({"asr_device": "banana"})
        self.assertTrue(any(item["status"] == "incompatible" and "ASR" in item["name"] for item in checks.values()))

    def test_unavailable_ollama_is_missing(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
            providers, "ollama_request", side_effect=providers.OllamaUnavailable("Ollama không phản hồi"),
        ):
            result = system_check.check({}, Path(temp))
        self.assertFalse(result["ready"])
        self.assertEqual({item["name"]: item["status"] for item in result["checks"]}["Ollama"], "missing")

    def test_missing_qwen_has_separate_status(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(providers, "ollama_request", return_value={"models": []}):
            result = system_check.check({}, Path(temp))
        status = {item["name"]: item["status"] for item in result["checks"]}
        self.assertEqual(status["Ollama"], "installed")
        self.assertEqual(status["Qwen"], "missing")

    def test_forced_gpu_without_cuda_is_incompatible(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(providers, "ollama_request", return_value={"models": []}), \
             patch.object(system_check, "whisper_cuda", return_value=(0, "Không tìm thấy CUDA")):
            result = system_check.check({"hardware_mode": "gpu"}, Path(temp))
        status = {item["name"]: item["status"] for item in result["checks"]}
        self.assertEqual(result["hardware"]["cuda_devices"], 0)
        self.assertEqual(status["Whisper CUDA"], "incompatible")

    def test_whisper_model_without_vocabulary_is_missing(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(providers, "ollama_request", return_value={"models": []}):
            data = Path(temp)
            weights = data / "models" / "whisper" / "small"
            weights.mkdir(parents=True)
            for name in ("config.json", "model.bin", "tokenizer.json"):
                (weights / name).write_bytes(b"fixture")
            result = system_check.check({"whisper_model": "small"}, data)
        status = {item["name"]: item["status"] for item in result["checks"]}
        self.assertEqual(status["Whisper model"], "missing")


if __name__ == "__main__":
    unittest.main()
