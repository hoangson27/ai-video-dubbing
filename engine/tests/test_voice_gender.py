import hashlib
import importlib
import builtins
import json
import math
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from dubbing import voice_gender


class VoiceGenderModelTests(unittest.TestCase):
    payload = b'verified classifier fixture'

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.hash_patch = patch.object(voice_gender, 'MODEL_SHA256', hashlib.sha256(self.payload).hexdigest())
        self.bytes_patch = patch.object(voice_gender, 'MODEL_BYTES', len(self.payload))
        self.hash_patch.start()
        self.bytes_patch.start()
        self.addCleanup(self.hash_patch.stop)
        self.addCleanup(self.bytes_patch.stop)

    def download(self, url, destination):
        self.assertIn(voice_gender.MODEL_REVISION, url)
        destination.write_bytes(self.payload)

    def test_missing_model_inspection_never_creates_directories_or_downloads(self):
        empty = self.root / 'not-created'
        with patch.object(voice_gender, '_download', side_effect=AssertionError('read-only')):
            self.assertFalse(voice_gender.model_status(empty)['ready'])
        self.assertFalse(empty.exists())

    def test_verified_install_is_reused_and_same_size_corruption_is_repaired(self):
        download = Mock(side_effect=self.download)
        model = voice_gender.ensure_model(self.root, download=download)
        self.assertTrue(voice_gender.model_status(self.root)['ready'])
        self.assertEqual(voice_gender.ensure_model(self.root, download=download), model)
        self.assertEqual(download.call_count, 1)
        model.write_bytes(b'x' * len(self.payload))
        self.assertFalse(voice_gender.model_status(self.root)['ready'])
        voice_gender.ensure_model(self.root, download=download)
        self.assertEqual(model.read_bytes(), self.payload)
        self.assertEqual(download.call_count, 2)
        self.assertEqual(len(list(model.parent.parent.glob('voice-gender.backup-*'))), 1)

    def test_failed_download_preserves_preexisting_model_and_diagnostic_stage(self):
        model = voice_gender.ensure_model(self.root, download=self.download)
        model.write_bytes(b'old incomplete data')
        with self.assertRaisesRegex(ValueError, 'SHA|size'):
            voice_gender.ensure_model(self.root, download=lambda _url, target: target.write_bytes(b'bad'))
        self.assertEqual(model.read_bytes(), b'old incomplete data')
        self.assertTrue(list(model.parent.parent.glob('.voice-gender-download-*')))

    def test_invalid_receipt_is_not_treated_as_ready(self):
        model = voice_gender.ensure_model(self.root, download=self.download)
        receipt = model.parent / 'receipt.json'
        for broken in ([], {}, {'classifier': 'other'}):
            receipt.write_text(json.dumps(broken))
            self.assertFalse(voice_gender.model_status(self.root)['ready'])

    def test_relative_root_and_linked_model_paths_are_rejected(self):
        self.assertFalse(voice_gender.model_status(Path('relative-data'))['ready'])
        link = self.root / 'models'
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Creating directory symlinks is not permitted by this host')
        with self.assertRaises(ValueError):
            voice_gender.ensure_model(self.root, download=self.download)


class VoiceGenderClassifierTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.feeds = []
        self.logits = np.array([[0, 4]], dtype=np.float32)
        self.input_name = 'input_values'
        owner = self

        class Session:
            def get_inputs(self):
                return [SimpleNamespace(name=owner.input_name, type='tensor(float)')]

            def run(self, names, feeds):
                owner.feeds.append(feeds)
                return [owner.logits]

        self.session_factory = Mock(return_value=Session())
        runtime = SimpleNamespace(SessionOptions=SimpleNamespace, InferenceSession=self.session_factory)
        status = {'ready': True, 'path': str(self.root / 'model.onnx'), 'detail': 'fixture'}
        self.status_patch = patch.object(voice_gender, 'model_status', return_value=status)
        self.runtime_patch = patch.dict(sys.modules, {'onnxruntime': runtime})
        self.status_patch.start()
        self.runtime_patch.start()
        self.addCleanup(self.status_patch.stop)
        self.addCleanup(self.runtime_patch.stop)

    def audio(self, seconds=2, rate=16000, channels=1, silence=False):
        path = self.root / f'audio-{rate}-{channels}-{seconds}-{silence}.wav'
        times = np.arange(round(rate * seconds)) / rate
        samples = np.zeros(times.size) if silence else .2 * np.sin(2 * math.pi * 220 * times)
        if channels == 2:
            samples = np.column_stack((samples, samples * .5))
        with wave.open(str(path), 'wb') as output:
            output.setnchannels(channels)
            output.setsampwidth(2)
            output.setframerate(rate)
            output.writeframes((samples * 32767).astype('<i2').tobytes())
        return path

    def test_known_labels_use_normalized_float_audio_and_reuse_one_cpu_session(self):
        classifier = voice_gender.VoiceGenderClassifier(self.root)
        self.assertEqual(self.session_factory.call_count, 0)
        source = self.audio()
        male = classifier.classify(source, 0, 2)
        self.assertEqual(male['gender'], 'male')
        self.assertGreater(male['confidence'], .95)
        feed = self.feeds[-1]['input_values']
        self.assertEqual(feed.shape, (1, 32000))
        self.assertEqual(feed.dtype, np.float32)
        self.assertAlmostEqual(float(feed.mean()), 0, places=5)
        self.assertAlmostEqual(float(feed.var()), 1, places=4)
        self.logits = np.array([[4, 0]], dtype=np.float32)
        self.assertEqual(classifier.classify(source, 0, 2)['gender'], 'female')
        self.assertEqual(self.session_factory.call_count, 1)
        self.assertEqual(self.session_factory.call_args.kwargs['providers'], ['CPUExecutionProvider'])

    def test_silence_and_short_regions_are_unknown_without_loading_runtime(self):
        classifier = voice_gender.VoiceGenderClassifier(self.root)
        self.assertEqual(classifier.classify(self.audio(silence=True), 0, 2)['gender'], 'unknown')
        self.assertEqual(classifier.classify(self.audio(), 0, .2)['gender'], 'unknown')
        self.assertEqual(self.session_factory.call_count, 0)

    def test_uncertain_probabilities_are_unknown(self):
        self.logits = np.array([[0, .1]], dtype=np.float32)
        result = voice_gender.VoiceGenderClassifier(self.root).classify(self.audio(), 0, 2)
        self.assertEqual(result['gender'], 'unknown')
        self.assertGreater(result['confidence'], .5)

    def test_read_is_bounded_for_long_segments_and_resamples_stereo(self):
        classifier = voice_gender.VoiceGenderClassifier(self.root)
        classifier.classify(self.audio(seconds=20, rate=48000, channels=2), 0, 20)
        feed = self.feeds[-1]['input_values']
        self.assertLessEqual(feed.shape[1], 16000 * 6)
        self.assertGreater(feed.shape[1], 0)

    def test_invalid_ranges_and_incompatible_runtime_outputs_are_rejected(self):
        classifier = voice_gender.VoiceGenderClassifier(self.root)
        source = self.audio()
        for start, end in ((-1, 1), (1, 0), (0, float('nan'))):
            with self.assertRaises(ValueError):
                classifier.classify(source, start, end)
        self.logits = np.array([[float('nan'), 1]])
        with self.assertRaises(RuntimeError):
            classifier.classify(source, 0, 2)

    def test_missing_model_does_not_attempt_download(self):
        with patch.object(voice_gender, 'model_status', return_value={'ready': False, 'detail': 'Run Setup'}), \
             patch.object(voice_gender, '_download', side_effect=AssertionError('Inference must stay offline')):
            with self.assertRaisesRegex(FileNotFoundError, 'Setup'):
                voice_gender.VoiceGenderClassifier(self.root)

    def test_unexpected_graph_inputs_are_rejected(self):
        self.input_name = 'untrusted_other_input'
        with self.assertRaises(RuntimeError):
            voice_gender.VoiceGenderClassifier(self.root).classify(self.audio(), 0, 2)


class VoiceGenderIntegrationTests(unittest.TestCase):
    def test_module_import_does_not_load_audio_or_inference_libraries(self):
        original = builtins.__import__

        def importing(name, *args, **kwargs):
            if name in ('numpy', 'onnxruntime', 'soundfile'):
                raise AssertionError('Heavy libraries must remain lazy')
            return original(name, *args, **kwargs)

        with patch.object(builtins, '__import__', side_effect=importing):
            importlib.reload(voice_gender)

    def test_setup_prepares_optional_classifier_even_when_tts_is_already_installed(self):
        from dubbing import setup_models
        utils = SimpleNamespace(download_model=Mock())
        with tempfile.TemporaryDirectory() as temporary, \
             patch.dict(sys.modules, {'faster_whisper.utils': utils, 'huggingface_hub': SimpleNamespace(snapshot_download=Mock())}), \
             patch.object(sys, 'argv', ['setup_models', '--data-dir', temporary]), \
             patch.object(setup_models, 'whisper_weights'), patch.object(setup_models, 'tts_cpu_weights'), \
             patch.object(setup_models, 'ensure_voice_gender_model') as prepare:
            setup_models.main()
        prepare.assert_called_once_with(Path(temporary))

    def test_optional_classifier_does_not_block_single_voice_readiness(self):
        from dubbing import providers, system_check
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(system_check, '_package', return_value=('installed', 'fixture')), \
             patch.object(system_check, '_inventory', return_value={}), \
             patch.object(system_check, 'resolve_tool', side_effect=lambda settings, tool: tool), \
             patch.object(system_check, '_command', side_effect=lambda args: f'{args[0]} version fixture'), \
             patch.object(system_check, 'whisper_cuda', return_value=(0, 'fixture')), \
             patch.object(providers, 'whisper_weights'), patch.object(providers, 'tts_cpu_weights'), \
             patch.object(providers, 'list_tts_voices', return_value=[{'id': 'voice', 'label': 'Voice'}]), \
             patch.object(providers, 'ollama_models', return_value=[{'name': providers.OLLAMA_DEFAULT_MODEL, 'size': 10}]), \
             patch.object(system_check, 'voice_gender_model_status', return_value={'status': 'missing', 'detail': 'Run Setup'}):
            report = system_check.check({'hardware_mode': 'cpu'}, Path(temporary))
        row = next(item for item in report['checks'] if item.get('id') == 'voice_gender')
        self.assertFalse(row['required'])
        self.assertEqual(row['status'], 'missing')
        self.assertTrue(report['ready'])

    def test_voice_gender_metadata_uses_only_explicit_preset_values(self):
        from dubbing import providers
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sdk = root / 'sdk'
            sdk.mkdir()
            presets = sdk / 'voices_v3_turbo.json'
            presets.write_text(json.dumps({'presets': {
                'Female preset': {'speaker_emb': [.1] * 192, 'gender': 'female'},
                'Male preset': {'speaker_emb': [.1] * 192, 'gender': 'MALE'},
                'Nam': {'speaker_emb': [.1] * 192},
            }}), encoding='utf-8')
            with patch.object(providers.metadata, 'distribution', return_value=SimpleNamespace(locate_file=lambda _: presets)):
                voices = providers.list_tts_voices(root)
        self.assertEqual({item['id']: item['gender'] for item in voices}, {
            'Female preset': 'female', 'Male preset': 'male', 'Nam': 'unknown',
        })


if __name__ == '__main__':
    unittest.main()
