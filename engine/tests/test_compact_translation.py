import copy
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers
from test_providers import MODEL, chat


def row(identity, text, **fields):
    return {'id': str(identity), 'text': text, 'start': identity, 'end': identity + 1.5, **fields}


class CompactTranslationTests(unittest.TestCase):
    def test_known_source_language_boundaries_split_groups_without_a_language_allowlist(self):
        languages = ['en', 'en', 'de', 'de', 'ar', 'ja', 'tr']
        rows = [row(index, 'Source text', asr_metadata={'language': language})
                for index, language in enumerate(languages)]
        seen, prompts = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requested = payload['format']['required']
                seen.append(requested)
                prompts.append(json.loads(payload['messages'][1]['content']))
                return chat(dict.fromkeys(requested, 'Bản dịch tiếng Việt.'))
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None)
        self.assertEqual(seen, [['0', '1'], ['2', '3'], ['4'], ['5'], ['6']])
        self.assertEqual(prompts[0]['context'], [])
        self.assertEqual(prompts[2]['context'], [
            {'id': '2', 'text': 'Bản dịch tiếng Việt.', 'source_language': 'vi'},
            {'id': '3', 'text': 'Bản dịch tiếng Việt.', 'source_language': 'vi'},
        ])

    def test_context_has_one_copy_of_each_cue_and_only_good_saved_examples(self):
        rows = [row(0, 'Please do not leave.', asr_metadata={'language': 'en'}),
                row(1, '现在出发'), row(2, 'Lina turned left.', asr_metadata={'language': 'en'}),
                row(3, 'Nous sommes arrivés.'), row(4, 'Turn on the light.', translation_stale=True)]
        before = copy.deepcopy(rows)
        seen = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                seen.append(payload)
                return chat({'2': 'Linh rẽ trái.'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                rows, {}, lambda *_: None, target_id='2', existing={
                    '0': 'Please do not leave.', '1': 'Bây giờ 出发',
                    '2': 'Old target', '3': 'Chúng tôi đã đến.', '4': 'Bật đèn lên.',
                })
        self.assertEqual(result, {'2': 'Linh rẽ trái.'})
        self.assertEqual(len(seen), 1)
        self.assertEqual(rows, before)
        prompt = json.loads(seen[0]['messages'][1]['content'])
        self.assertIn('context', prompt)
        self.assertEqual(prompt['context'], [
            {'id': '0', 'text': rows[0]['text']}, {'id': '1', 'text': rows[1]['text']},
            {'id': '3', 'text': rows[3]['text'], 'translation': 'Chúng tôi đã đến.'},
            {'id': '4', 'text': rows[4]['text']},
        ])
        self.assertEqual(prompt['segments'], [{'id': '2', 'text': rows[2]['text'], 'seconds': 1.5, 'source_language': 'en'}])
        serialized = seen[0]['messages'][1]['content']
        for item in rows:
            self.assertEqual(serialized.count(item['text']), 1)
        self.assertNotIn('Old target', serialized)
        self.assertEqual(seen[0]['format']['properties'], {'2': {'type': 'string'}})

    def test_confirmed_profile_terms_and_repair_feedback_apply_to_relevant_source_only(self):
        self.assertIn('repair_issues', inspect.signature(providers.OllamaTranslator.translate).parameters)
        rows = [row(0, 'Ann saw Lina near 東京.'), row(1, 'A different scene.')]
        options = {'text_profile': {'version': 1, 'topic': 'Du lịch', 'terms': [
            {'source': 'Lina', 'translation': 'Linh', 'spoken': 'Lin', 'status': 'confirmed', 'source_ids': []},
            {'source': '東京', 'translation': 'Tokyo', 'spoken': '', 'status': 'confirmed', 'source_ids': []},
            {'source': 'Anna', 'translation': 'An-na', 'spoken': '', 'status': 'confirmed', 'source_ids': []},
            {'source': 'Ann', 'translation': 'An', 'spoken': '', 'status': 'proposed', 'source_ids': []},
        ]}}
        with patch.object(providers, 'ollama_request', side_effect=[{'models': [MODEL]}, chat({'0': 'Linh.'}), {}]) as requests:
            providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, options, lambda *_: None, target_id='0',
                                                      repair_issues={'0': 'Còn tiếng Anh', '1': 'Unrelated'})
        payload = next(call.args[1] for call in requests.call_args_list if call.args[0] == '/api/chat')
        prompt = json.loads(payload['messages'][1]['content'])
        self.assertEqual(prompt['consistency_profile'], {'topic': 'Du lịch', 'terms': [
            {'source': 'Lina', 'translation': 'Linh'}, {'source': '東京', 'translation': 'Tokyo'},
        ]})
        self.assertEqual(prompt['segments'][0]['repair_issue'], 'Còn tiếng Anh')
        self.assertNotIn('Unrelated', payload['messages'][1]['content'])

    def test_receipt_preserves_unparsed_response_in_each_checkpoint_and_final_result(self):
        rows = [row(index, 'Bonjour.') for index in range(9)]
        response = {'message': {'content': '{"0":"Xin chào", "1":"phản hồi bị cắt'}, 'done': False}
        later = chat({'8': 'Xin chào.'})
        saved = []
        with patch.object(providers, 'ollama_request', side_effect=[{'models': [MODEL]}, response, later, {}]):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(result['0'], 'Xin chào')
        self.assertEqual(result['1'], '')
        self.assertTrue(hasattr(saved[0], 'receipts'))
        self.assertEqual(len(saved[0].receipts), 1)
        self.assertEqual(len(saved[1].receipts), 1)
        self.assertEqual(saved[0].receipts[0]['ids'], [str(index) for index in range(8)])
        self.assertEqual(saved[0].receipts[0]['response'], response)
        self.assertEqual(saved[1].receipts[0]['response'], later)
        self.assertEqual(saved[0].receipts[0]['request']['format']['required'], [str(index) for index in range(8)])
        self.assertEqual(result.receipts, saved[0].receipts + saved[1].receipts)

    def test_review_flagged_checkpoint_value_is_not_used_as_a_targeted_repair_example(self):
        rows = [row(0, 'The train has arrived.'), row(1, 'Please get off.')]
        existing = providers.TranslationBatch({'0': 'Tàu đã đến.'}, issues={'0': 'Response was truncated'})
        with patch.object(providers, 'ollama_request', side_effect=[{'models': [MODEL]}, chat({'1': 'Xin hãy xuống tàu.'}), {}]) as requests:
            providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None, target_id='1', existing=existing)
        payload = next(call.args[1] for call in requests.call_args_list if call.args[0] == '/api/chat')
        self.assertNotIn('translation', json.loads(payload['messages'][1]['content'])['context'][0])

    def test_continuing_and_resuming_use_the_same_accepted_checkpoint_examples(self):
        rows = [row(index, 'Bonjour.') for index in range(9)]
        translations = {str(index): 'Xin chào mọi người.' for index in range(8)}
        malformed = chat(translations)
        malformed['message']['content'] = json.dumps(translations)[:-1] + ',"9":'
        cases = [
            ('complete', chat(translations), ['6', '7']),
            ('foreign cue', chat({**translations, '7': '你好'}), ['6']),
            ('malformed', malformed, []),
        ]
        model_list = {'models': [MODEL]}
        later = chat({'8': 'Xin chào.'})
        for name, first, eligible in cases:
            with self.subTest(response=name):
                saved = []
                existing = providers.TranslationBatch(issues={'7': 'Earlier review issue'})
                with patch.object(providers, 'ollama_request', side_effect=[model_list, first, later, {}]) as request:
                    providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None, existing=existing, on_batch=saved.append)
                uninterrupted = [call.args[1] for call in request.call_args_list if call.args[0] == '/api/chat']
                with patch.object(providers, 'ollama_request', side_effect=[model_list, later, {}]) as request:
                    providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(rows, {}, lambda *_: None, existing=saved[0])
                resumed = [call.args[1] for call in request.call_args_list if call.args[0] == '/api/chat']

                self.assertEqual(len(uninterrupted), 2)
                self.assertEqual(resumed, uninterrupted[1:])
                context = json.loads(resumed[0]['messages'][1]['content'])['context']
                self.assertEqual([item['id'] for item in context if 'translation' in item], eligible)
                self.assertEqual(existing.issues, {'7': 'Earlier review issue'})

    def test_cancel_after_chat_checkpoints_every_completed_response_before_logging(self):
        class Cancelled(RuntimeError):
            pass

        rows = [row(0, 'Bonjour.'), row(1, 'Au revoir.')]
        complete = chat({'0': 'Xin chào.', '1': 'Tạm biệt.'})
        malformed = dict(complete, message={'content': '{"0":"Xin chào.","1":'})
        repeated = providers.OllamaHTTPError(500, b'token repeat limit reached')
        cases = [
            ('complete', complete, {'0': 'Xin chào.', '1': 'Tạm biệt.'}),
            ('malformed', malformed, {'0': 'Xin chào.', '1': ''}),
            ('missing', chat({'0': 'Xin chào.'}), {'0': 'Xin chào.', '1': ''}),
            ('incomplete', dict(complete, done_reason='length'), {'0': 'Xin chào.', '1': 'Tạm biệt.'}),
            ('extra', chat({'0': 'Xin chào.', '1': 'Tạm biệt.', '9': 'Dư'}), {'0': 'Xin chào.', '1': 'Tạm biệt.'}),
            ('repeat guard', repeated, {'0': '', '1': ''}),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'cancel'

            def emit(*_):
                if marker.exists():
                    raise Cancelled('cancel after response')

            for name, response, expected in cases:
                with self.subTest(response=name):
                    saved, chats = [], []
                    marker.unlink(missing_ok=True)

                    def request(endpoint, payload=None, **_):
                        if endpoint == '/api/tags':
                            return {'models': [MODEL]}
                        if endpoint == '/api/chat':
                            chats.append(payload)
                            marker.touch()
                            if isinstance(response, Exception):
                                raise response
                            return response
                        return {}

                    translator = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'})
                    with patch.object(providers, 'ollama_request', side_effect=request):
                        with self.assertRaises(Cancelled):
                            translator.translate(rows, {}, emit, on_batch=saved.append)
                        self.assertEqual(saved, [expected])
                        receipt = saved[0].receipts[0]
                        self.assertEqual(receipt['ids'], ['0', '1'])
                        self.assertEqual(receipt['request'], chats[0])
                        self.assertEqual(receipt['response'], {'status': 500, 'detail': repeated.detail}
                                         if response is repeated else response)
                        marker.unlink()
                        self.assertEqual(translator.translate(rows, {}, emit, existing=saved[0]), expected)
                    self.assertEqual(len(chats), 1)


if __name__ == '__main__':
    unittest.main()
