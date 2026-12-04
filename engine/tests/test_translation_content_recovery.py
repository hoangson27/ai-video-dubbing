import unittest
from unittest.mock import patch

from dubbing import providers


MODEL = {'name': 'qwen2.5:3b', 'model': 'qwen2.5:3b', 'size': 1900000000,
         'digest': 'local', 'details': {'format': 'gguf', 'family': 'qwen2'}}
ROWS = [{'id': str(index), 'start': index, 'end': index + 1, 'text': f'Source {index}'}
        for index in range(1, 4)]


def reply(content, **fields):
    return {'done': True, 'done_reason': 'stop', 'message': {'content': content}, **fields}


class TranslationContentRecoveryTests(unittest.TestCase):
    def translate(self, response, *, rows=None):
        saved, requests, logs = [], [], []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                if isinstance(response, Exception):
                    raise response
                return response
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows or ROWS, {},
                lambda level, message: logs.append(message), on_batch=saved.append)
        return result, saved, requests, logs

    def test_incomplete_object_keeps_only_complete_raw_strings_and_flags_all_ids(self):
        result, saved, requests, _ = self.translate(reply(
            '{"1":"  Nội dung \\"giữ nguyên\\".  ","2":"Hoàn tất\\nDòng hai","3":"Câu đang dở',
            done_reason='length'))
        self.assertEqual(result, {'1': '  Nội dung "giữ nguyên".  ', '2': 'Hoàn tất\nDòng hai', '3': ''})
        self.assertEqual(set(result.issues), {'1', '2', '3'})
        self.assertEqual(saved[0].issues, result.issues)
        self.assertEqual(len(requests), 1)

    def test_duplicate_decoded_ids_are_ambiguous_but_other_complete_values_survive(self):
        result, _, requests, _ = self.translate(reply('{"1":"First","\\u0031":"Second","2":"Kept","3":"Last"}'))
        self.assertEqual(result, {'1': '', '2': 'Kept', '3': 'Last'})
        self.assertEqual(set(result.issues), {'1', '2', '3'})
        self.assertEqual(len(requests), 1)

    def test_truncated_duplicate_value_does_not_reuse_first_ambiguous_value(self):
        result, _, _, _ = self.translate(reply('{"1":"First","2":"Kept","1":"Unfinished'))
        self.assertEqual(result, {'1': '', '2': 'Kept', '3': ''})
        self.assertEqual(set(result.issues), {'1', '2', '3'})

    def test_parser_never_extracts_nested_or_quoted_fake_fields_or_resumes_after_damage(self):
        contents = [
            '[{"1":"Nested"}]',
            'prefix {"1":"Not an object prefix"}',
            '{"note":"text containing \\"1\\": \\"Fake\\"","2":{"1":"Nested"},"3":"Safe"',
            '{"1":"Good","2":broken,"3":"Must not resynchronize"}',
        ]
        expected = [{'1': '', '2': '', '3': ''}, {'1': '', '2': '', '3': ''},
                    {'1': '', '2': '', '3': 'Safe'}, {'1': 'Good', '2': '', '3': ''}]
        for content, values in zip(contents, expected):
            with self.subTest(content=content):
                result, _, requests, _ = self.translate(reply(content))
                self.assertEqual(result, values)
                self.assertEqual(set(result.issues), {'1', '2', '3'})
                self.assertEqual(len(requests), 1)

    def test_missing_or_nonstring_content_is_saved_for_review_without_second_call(self):
        for response in ({'done': True}, reply(None), reply(['not text']), reply('not JSON')):
            with self.subTest(response=response):
                result, _, requests, _ = self.translate(response)
                self.assertEqual(result, {'1': '', '2': '', '3': ''})
                self.assertEqual(set(result.issues), {'1', '2', '3'})
                self.assertEqual(len(requests), 1)

    def test_complete_json_from_unfinished_response_keeps_values_and_review_issues(self):
        result, _, requests, _ = self.translate(reply('{"1":"Raw","2":"  ","3":"你好"}', done=False))
        self.assertEqual(result, {'1': 'Raw', '2': '  ', '3': '你好'})
        self.assertEqual(set(result.issues), {'1', '2', '3'})
        self.assertEqual(len(requests), 1)

    def test_valid_json_keeps_existing_extra_and_missing_value_behavior(self):
        result, saved, requests, logs = self.translate(reply('{"1":" Raw ","2":null,"extra":"ignored"}'))
        self.assertEqual(result, {'1': ' Raw ', '2': '', '3': ''})
        self.assertFalse(result.issues)
        self.assertFalse(saved[0].issues)
        self.assertEqual(len(requests), 1)
        self.assertTrue(any('thiếu chuỗi' in message for message in logs))
        self.assertTrue(any('thêm ID' in message for message in logs))

    def test_known_repeat_abort_keeps_missing_ids_as_reviewable_blank_without_body_or_retry(self):
        result, saved, requests, logs = self.translate(providers.OllamaHTTPError(500,
            b'{"error":"prediction aborted, token repeat limit reached; PRIVATE"}'))
        self.assertEqual(result, {'1': '', '2': '', '3': ''})
        self.assertEqual(set(result.issues), {'1', '2', '3'})
        self.assertEqual(saved[0].issues, result.issues)
        self.assertEqual(len(requests), 1)
        self.assertFalse(any('PRIVATE' in message for message in logs))

    def test_repeat_abort_first_batch_does_not_stop_next_requested_batch(self):
        rows = [{'id': str(index), 'start': index, 'end': index + 1, 'text': f'Source {index}'}
                for index in range(1, 10)]
        saved, requests = [], []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                if len(requests) == 1:
                    raise providers.OllamaHTTPError(500, b'{"error":"token repeat limit reached"}')
                return reply('{"9":"Last"}')
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(result['9'], 'Last')
        self.assertEqual(set(result.issues), {str(index) for index in range(1, 9)})
        self.assertEqual(len(requests), 2)
        self.assertEqual(len(saved), 2)
        saved[0].issues['1'] = 'Changed callback copy'
        self.assertNotEqual(saved[0].issues['1'], result.issues['1'])

    def test_unknown_500_out_of_memory_and_transport_errors_still_raise(self):
        failures = [providers.OllamaHTTPError(500, b'{"error":"unknown failure"}'),
                    providers.OllamaHTTPError(400, b'{"error":"prediction aborted, token repeat limit reached"}'),
                    providers.OllamaHTTPError(500, b'{"error":"out of memory; token repeat limit reached"}'),
                    providers.OllamaUnavailable('connection failed'), RuntimeError('token repeat limit reached')]
        for failure in failures:
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                self.translate(failure)

    def test_batch_copy_preserves_review_issues_independently(self):
        original = providers.TranslationBatch({'1': 'Text'}, issues={'1': 'Review'})
        copied = providers.TranslationBatch(original)
        copied.issues['1'] = 'Other'
        self.assertEqual(original.issues, {'1': 'Review'})
        self.assertEqual(copied, original)

    def test_empty_transcript_returns_batch_without_requesting_model(self):
        with patch.object(providers, 'ollama_request') as request:
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate([], {}, lambda *_: None)
        self.assertEqual(result, {})
        self.assertEqual(result.issues, {})
        request.assert_not_called()

    def test_resume_preserves_existing_batch_issues_for_reused_requested_ids_only(self):
        existing = providers.TranslationBatch({'1': 'Saved', '2': '', 'unknown': 'Ignored'},
                                              issues={'1': 'Saved issue', '2': 'Empty issue', 'unknown': 'Ignore issue'})
        saved = []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                return reply('{"3":"New"}')
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(ROWS, {}, lambda *_: None,
                                                              existing=existing, on_batch=saved.append)
        self.assertEqual(result, {'1': 'Saved', '2': '', '3': 'New'})
        self.assertEqual(result.issues, {'1': 'Saved issue', '2': 'Empty issue'})
        self.assertEqual(saved[0].issues, {})
        result.issues['1'] = 'Changed copy'
        self.assertEqual(existing.issues['1'], 'Saved issue')

    def test_targeted_retranslation_excludes_old_target_value_and_old_target_issue(self):
        existing = providers.TranslationBatch({'1': 'Old target', '2': 'Neighbor'},
                                              issues={'1': 'Old target issue', '2': 'Neighbor issue'})
        requests = []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                return reply('{"1":"New target"}')
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(ROWS, {}, lambda *_: None,
                                                              target_id='1', existing=existing)
        self.assertEqual(result, {'1': 'New target'})
        self.assertEqual(result.issues, {})
        self.assertEqual(requests[0]['format']['required'], ['1'])
        self.assertNotIn('Old target', requests[0]['messages'][1]['content'])


if __name__ == '__main__':
    unittest.main()
