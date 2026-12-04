import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf

from dubbing import providers


MODEL = {'model': 'qwen2.5:3b', 'name': 'qwen2.5:3b', 'size': 1900000000,
         'digest': 'local', 'details': {'format': 'gguf', 'family': 'qwen2'}}
SEGMENTS = [
    {'id': '2269', 'start': 0.0, 'end': 1.0, 'text': '穿著一件'},
    {'id': '2270', 'start': 1.0, 'end': 2.0, 'text': '藍色的'},
    {'id': '2271', 'start': 2.0, 'end': 3.0, 'text': '衣服'},
]


def chat(values):
    return {'model': MODEL['model'], 'done': True, 'done_reason': 'stop',
            'message': {'role': 'assistant', 'content': json.dumps(values)}}


def clear_language_caches():
    providers._translation_language_detector.cache_clear()
    providers._latin_language_issue.cache_clear()


class VietnameseOutputTests(unittest.TestCase):
    def test_checker_reports_foreign_scripts_and_languages_as_advice(self):
        for text in ('穿著一件', 'Áo màu 藍色', 'シャツ', '셔츠', 'áo Ь', 'áo α', 'áo مرحبا',
                     "vêtue d'une simple", 'robe bleue', "achetée avec l'argent", 'your shoes',
                     'Where are you going?', 'Je ne...', '« Ce dont tu as', '— Where are you going?', '...'):
            with self.subTest(text=text):
                self.assertIsNotNone(providers.translation_issue('source', text))

    def test_checker_preserves_vietnamese_names_numbers_and_address_particles(self):
        for text in ('mặc một chiếc', 'màu xanh', 'áo', 'noi qui moi', 'Toi dang mac ao xanh.',
                     'Tu ai ma biet?', 'Tu ne, toi o day.', 'Jean-Luc Picard', 'Jean de La Fontaine',
                     'Will Smith and Tom Cruise', 'HʼHen Niê', 'Ông Ramírez à', 'Ông Ramírez nhé',
                     '007', '٠١٢', unicodedata.normalize('NFD', 'Tôi mặc áo màu xanh.')):
            with self.subTest(text=text):
                self.assertIsNone(providers.translation_issue('source', text))

    def test_source_echo_advice_remains_source_aware(self):
        self.assertIsNotNone(providers.translation_issue('qui comptent pour moi.', 'QUI comptent pour MOI!'))
        self.assertIsNotNone(providers.translation_issue('À partir de maintenant', 'À partir de maintenant'))
        self.assertIsNone(providers.translation_issue('noi qui moi', 'noi qui moi'))
        self.assertIsNone(providers.translation_issue('Tôi mặc áo màu xanh.', 'Tôi mặc áo màu xanh.'))

    def test_advisory_scores_are_cached_by_normalized_text(self):
        clear_language_caches()
        self.addCleanup(clear_language_caches)
        detector = providers._translation_language_detector()
        calls = []

        def scores(text):
            calls.append(text)
            return detector.compute_language_confidence_values(text)

        with patch.object(providers, '_translation_language_detector', return_value=SimpleNamespace(compute_language_confidence_values=scores)):
            self.assertIsNone(providers.translation_issue('source one', 'Tôi đang thử bộ nhớ đệm.'))
            self.assertIsNone(providers.translation_issue('source two', unicodedata.normalize('NFD', 'Tôi đang thử bộ nhớ đệm.')))
        self.assertEqual(calls, ['Tôi đang thử bộ nhớ đệm.'])

    def test_missing_advisory_detector_does_not_prevent_saving_model_output(self):
        clear_language_caches()
        self.addCleanup(clear_language_caches)
        requests = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                return chat({'2269': '穿著一件'})
            return {}

        with patch.dict(sys.modules, {'lingua': None}), patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(RuntimeError, 'Thiết lập tự động'):
                providers.translation_issue('source', 'Đây là nội dung kiểm tra thiết lập.')
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS[:1], {}, lambda *_: None)
        self.assertEqual(result, {'2269': '穿著一件'})
        self.assertEqual(len(requests), 1)

    def test_target_language_defaults_to_vietnamese_and_rejects_unsupported_targets(self):
        payload = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'})._payload('qwen2.5:3b', 'cpu', SEGMENTS, [], {})
        self.assertEqual(json.loads(payload['messages'][1]['content'])['target_language'], 'vi')
        for target in ('en', 'zh', '', None):
            with self.subTest(target=target), patch.object(providers, 'ollama_request', side_effect=AssertionError('no provider access')):
                with self.assertRaisesRegex(ValueError, 'vi|tiếng Việt'):
                    providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate([], {'target_language': target}, lambda *_: None)

    def test_schema_uses_unrestricted_json_strings(self):
        payload = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'})._payload('qwen2.5:3b', 'cpu', SEGMENTS, [], {})
        for specification in payload['format']['properties'].values():
            self.assertEqual(specification, {'type': 'string'})

    def test_foreign_output_is_saved_verbatim_and_later_batches_continue_without_retry(self):
        segments = [{'id': str(index), 'start': index, 'end': index + 1, 'text': 'Bonjour.'} for index in range(9)]
        outputs = ['穿著一件', '  robe bleue  ', '...', '"áo" \\ màu xanh', '', 'màu xanh', 'Áo màu 藍色', '衣服', 'Elle est là']
        requests, saved = [], []
        before = [dict(item) for item in segments]

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                ids = payload['format']['required']
                requests.append(ids)
                return chat({key: outputs[int(key)] for key in reversed(ids)})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request), \
             patch.object(providers, 'translation_issue', side_effect=AssertionError('advice must not gate model output')):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(segments, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(requests, [[str(index) for index in range(8)], ['8']])
        self.assertEqual(result, {str(index): value for index, value in enumerate(outputs)})
        self.assertEqual(len(saved), 2)
        self.assertEqual(segments, before)

    def test_flagged_existing_strings_are_reused_without_retranslation(self):
        segments = [dict(item, translation_error='QA: cần xem lại') for item in SEGMENTS]
        existing = {'2269': "vêtú d'une simple", '2270': '  藍色的  ', '2271': ''}
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('existing strings must be reused')):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(segments, {}, lambda *_: None, existing=existing)
        self.assertEqual(result, existing)

    def test_missing_and_nonstring_values_become_empty_while_good_values_are_kept(self):
        requests, saved, warnings = [], [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload['format']['required'])
                return chat({'2269': '  Áo xanh.  ', '2270': None, 'unexpected': 'ignored'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                SEGMENTS, {}, lambda level, message: warnings.append(message) if level == 'warning' else None, on_batch=saved.append,
            )
        self.assertEqual(requests, [['2269', '2270', '2271']])
        self.assertEqual(result, {'2269': '  Áo xanh.  ', '2270': '', '2271': ''})
        self.assertEqual(saved, [result])
        self.assertTrue(any('2270' in message and '2271' in message for message in warnings))

    def test_malformed_json_is_flagged_after_a_single_call(self):
        requests = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload['format']['required'])
                reply = chat({})
                reply['message']['content'] = '{'
                return reply
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS[:1], {}, lambda *_: None)
        self.assertEqual(requests, [['2269']])
        self.assertEqual(result, {'2269': ''})
        self.assertIn('2269', result.issues)
        self.assertIn('chưa hoàn tất', result.issues['2269'])


class VietnameseSpeechGuardTests(unittest.TestCase):
    def test_supported_latin_text_reaches_inference_without_adapter_language_gate(self):
        from vieneu_utils.phonemize_text import normalize_to_chunks_v3_with_gaps
        text = 'robe bleue'
        samples = np.array([0.0, 0.25, -0.25, 0.0], dtype=np.float32)
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            inputs = []

            def infer(value, **_):
                inputs.append(value)
                return samples

            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            speech.tts = SimpleNamespace(infer=infer, sample_rate=48000)
            destination = Path(temp) / 'audio.wav'
            with patch('vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps', wraps=normalize_to_chunks_v3_with_gaps) as normalize, \
                 patch.object(providers, 'translation_issue', side_effect=AssertionError('language advice cannot gate TTS')):
                speech.synthesize(text, '', destination)
            normalize.assert_called_once_with(text)
            self.assertEqual(inputs, [text])
            actual, rate = sf.read(destination, dtype='float32')
            self.assertEqual(rate, 48000)
            np.testing.assert_array_equal(actual, samples)

    def test_real_cjk_normalization_empty_is_a_technical_error_without_loading_a_model(self):
        from vieneu_utils.phonemize_text import normalize_to_chunks_v3_with_gaps
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            destination = Path(temp) / 'audio.wav'
            with patch('vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps', wraps=normalize_to_chunks_v3_with_gaps) as normalize, \
                 patch.object(speech, '_load', side_effect=AssertionError('normalization is empty')):
                with self.assertRaisesRegex(ValueError, 'chuẩn hóa.*trống'):
                    speech.synthesize('穿著一件', '', destination)
            normalize.assert_called_once_with('穿著一件')
            self.assertIsNone(speech.tts)
            self.assertFalse(destination.exists())

    def test_unicode_decimal_digits_are_preserved_for_sdk_normalization_and_inference(self):
        from vieneu_utils.phonemize_text import normalize_to_chunks_v3_with_gaps
        samples = np.array([0.0, 0.25, -0.25, 0.0], dtype=np.float32)
        for text, spoken_text in (('٠١٢', '012'), ('१२३', '123'),
                                  ('Tôi có ٣ chiếc áo, giá １２ đồng.', 'Tôi có 3 chiếc áo, giá 12 đồng.')):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
                inputs = []

                def infer(value, **_):
                    inputs.append(value)
                    return samples

                speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
                speech.tts = SimpleNamespace(infer=infer, sample_rate=48000)
                destination = Path(temp) / 'audio.wav'
                with patch('vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps', wraps=normalize_to_chunks_v3_with_gaps) as normalize:
                    speech.synthesize(text, '', destination)
                normalize.assert_called_once_with(spoken_text)
                self.assertEqual(inputs, [spoken_text])
                actual, rate = sf.read(destination, dtype='float32')
                self.assertEqual(rate, 48000)
                np.testing.assert_array_equal(actual, samples)

    def test_sdk_normalizer_is_consulted_even_for_latin_input(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            with patch('vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps', return_value=([], [])), \
                 patch.object(speech, '_load', side_effect=AssertionError('must stay unloaded')):
                with self.assertRaisesRegex(ValueError, 'chuẩn hóa.*trống'):
                    speech.synthesize('Xin chào.', '', Path(temp) / 'audio.wav')


if __name__ == '__main__':
    unittest.main()
