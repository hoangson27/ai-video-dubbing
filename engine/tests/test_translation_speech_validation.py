import json
import unittest
from unittest.mock import patch

from dubbing import providers


MODEL = {'model': 'qwen2.5:3b', 'name': 'qwen2.5:3b', 'size': 1900000000,
         'digest': 'local', 'details': {'format': 'gguf', 'family': 'qwen2'}}
SEGMENTS = [
    {'id': '1', 'start': 0.0, 'end': 1.0, 'text': '你好，丽娜。'},
    {'id': '2', 'start': 1.2, 'end': 2.4, 'text': 'Where are you going?'},
]


def chat(values):
    return {'model': MODEL['model'], 'done': True, 'done_reason': 'stop',
            'message': {'role': 'assistant', 'content': json.dumps(values)}}


class TranslationSpeechValidationTests(unittest.TestCase):
    def test_punctuation_output_is_saved_after_one_request(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload['format']['required'])
                return chat({'1': 'Chào Lina.', '2': '«'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(requests, [['1', '2']])
        self.assertEqual(saved, [{'1': 'Chào Lina.', '2': '«'}])
        self.assertEqual(result, {'1': 'Chào Lina.', '2': '«'})
        self.assertIsNotNone(providers.translation_issue(SEGMENTS[1]['text'], result['2']))

    def test_existing_punctuation_and_foreign_strings_are_reused_without_requests(self):
        segments = [dict(SEGMENTS[0], translation_error='QA: cần xem lại'), SEGMENTS[1]]
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('existing text must be retained')):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                segments, {}, lambda *_: None, existing={'1': '«', '2': '  robe bleue  '},
            )
        self.assertEqual(result, {'1': '«', '2': '  robe bleue  '})

    def test_empty_output_is_saved_without_a_second_request(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload['format']['required'])
                return chat({'1': 'Chào Lina.', '2': ''})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(requests, [['1', '2']])
        self.assertEqual(saved, [{'1': 'Chào Lina.', '2': ''}])
        self.assertEqual(result['2'], '')

    def test_nonspoken_source_may_keep_punctuation(self):
        segments = [{'id': '1', 'start': 0.0, 'end': 1.0, 'text': '...'}]
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('existing punctuation is retained')):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(segments, {}, lambda *_: None, existing={'1': '«'})
        self.assertEqual(result, {'1': '«'})

    def test_unicode_letters_and_numbers_are_spoken_content(self):
        for text in ('Ừ', '你好', '٠١٢', '2026'):
            with self.subTest(text=text):
                self.assertTrue(providers.contains_speech(text))
                segments = [{'id': '1', 'start': 0.0, 'end': 1.0, 'text': text}]
                with patch.object(providers, 'ollama_request', side_effect=AssertionError('existing text must resume')):
                    result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(segments, {}, lambda *_: None, existing={'1': text})
                self.assertEqual(result, {'1': text})


if __name__ == '__main__':
    unittest.main()
