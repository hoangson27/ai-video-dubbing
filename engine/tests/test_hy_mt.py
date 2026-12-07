import copy
import json
import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers

REAL_TRANSLATOR = providers.OllamaTranslator
REAL_IDENTITY = providers.translation_identity


MODEL_NAME = 'hy-mt3:1.8b-q8_0'
MODEL = {'name': MODEL_NAME, 'model': MODEL_NAME, 'size': 1908528448,
         'digest': 'a' * 64, 'details': {'family': 'hunyuan-dense', 'quantization_level': 'Q8_0'}}


def cue(identity, text):
    return {'id': str(identity), 'text': text, 'start': identity * 2, 'end': identity * 2 + 1.8,
            'asr_metadata': {'language': 'zh'}}


def reply(text, **fields):
    return {'model': MODEL_NAME, 'done': True, 'done_reason': 'stop',
            'message': {'role': 'assistant', 'content': text}, **fields}


class HyMTTests(unittest.TestCase):
    def run_translator(self, rows, responses, *, settings=None, options=None, existing=None, on_batch=None):
        calls = []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                calls.append(copy.deepcopy(payload))
                value = responses[len(calls) - 1]
                if isinstance(value, Exception):
                    raise value
                return value
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator(dict(ollama_model=MODEL_NAME, **(settings or {}))).translate(
                rows, options or {}, lambda *_: None, existing=existing, on_batch=on_batch)
        return result, calls

    def test_default_model_has_distinct_direct_prompt_identity(self):
        self.assertEqual(providers.OLLAMA_DEFAULT_MODEL, MODEL_NAME)
        identity = providers.translation_identity({}, resolve_model=False)
        self.assertEqual(identity['model'], MODEL_NAME)
        self.assertEqual(identity['prompt_version'], 'hy-mt-direct-1')
        self.assertEqual(providers.translation_identity({'ollama_model': 'qwen2.5:3b'}, resolve_model=False)['prompt_version'],
                         'vi-dubbing-3')

    def test_missing_default_uses_verified_setup_instead_of_library_pull(self):
        with self.assertRaisesRegex(FileNotFoundError, 'Thiết lập tự động') as failure:
            providers.local_ollama_model({}, [])
        self.assertNotIn('ollama pull', str(failure.exception))
        with self.assertRaisesRegex(FileNotFoundError, 'ollama pull qwen2.5:3b'):
            providers.local_ollama_model({'ollama_model': 'qwen2.5:3b'}, [])

    def test_direct_first_pass_owns_ids_outside_model_and_saves_every_raw_response(self):
        rows = [cue(1, '这样煎个十秒钟'), cue(2, '把它翻面')]
        before = copy.deepcopy(rows)
        saved = []
        result, calls = self.run_translator(rows, [reply('Chiên như vậy mười giây.'), reply('Lật mặt nó.')], on_batch=saved.append)
        self.assertEqual(result, {'1': 'Chiên như vậy mười giây.', '2': 'Lật mặt nó.'})
        self.assertEqual(rows, before)
        self.assertEqual(len(calls), 2)
        self.assertEqual([list(batch) for batch in saved], [['1'], ['2']])
        for index, payload in enumerate(calls):
            self.assertNotIn('format', payload)
            self.assertEqual([message['role'] for message in payload['messages']], ['user'])
            text = payload['messages'][0]['content']
            self.assertIn(rows[index]['text'], text)
            self.assertNotIn(rows[1 - index]['text'], text)
            self.assertNotIn('seconds', text)
            self.assertNotIn('"id"', text)
            self.assertTrue(text.endswith('without any additional explanation:\n\n' + rows[index]['text']))
            self.assertNotIn('[Source Text]', text)
            self.assertEqual(payload['options']['num_ctx'], 2048)
            self.assertEqual(payload['options']['temperature'], .7)
            self.assertEqual(payload['options']['top_p'], .6)
            self.assertEqual(payload['options']['top_k'], 20)
            self.assertEqual(payload['options']['repeat_penalty'], 1.05)
            self.assertEqual(saved[index].receipts[0]['ids'], [rows[index]['id']])
            self.assertEqual(saved[index].receipts[0]['request'], payload)
        self.assertEqual(result.receipts, saved[0].receipts + saved[1].receipts)

    def test_direct_prompt_uses_confirmed_relevant_terms_style_and_no_video_dictionary(self):
        options = {'style': 'Lịch sự, ngắn gọn', 'character_names': 'Jean = Giăng', 'addressing': 'tôi/bạn',
                   'glossary': 'Tên riêng giữ nguyên', 'text_profile': {'version': 1, 'topic': 'Du lịch', 'terms': [
                       {'source': '海苔', 'translation': 'rong biển', 'spoken': '', 'status': 'confirmed'},
                       {'source': '芝士', 'translation': 'phô mai', 'spoken': '', 'status': 'confirmed'},
                       {'source': '海', 'translation': 'biển đề xuất', 'spoken': '', 'status': 'proposed'}]}}
        _, calls = self.run_translator([cue(1, '海苔')], [reply('Rong biển.')], options=options)
        text = calls[0]['messages'][0]['content']
        for expected in ('rong biển', 'Du lịch', 'Lịch sự, ngắn gọn', 'Jean = Giăng', 'tôi/bạn', 'Tên riêng giữ nguyên'):
            self.assertIn(expected, text)
        for absent in ('phô mai', 'biển đề xuất', 'mì lạnh', 'xúc xích'):
            self.assertNotIn(absent, text)

    def test_saved_bad_results_are_not_silently_retried_on_resume(self):
        rows = [cue(1, '原文'), cue(2, '再见')]
        result, calls = self.run_translator(rows, [reply('Tạm biệt.')], existing={'1': '原文'})
        self.assertEqual(result, {'1': '原文', '2': 'Tạm biệt.'})
        self.assertEqual(len(calls), 1)
        self.assertIn('再见', calls[0]['messages'][0]['content'])

    def test_foreign_empty_incomplete_and_invalid_content_are_preserved_without_retry(self):
        for response, expected in [(reply('原文'), '原文'), (reply(''), ''),
                                   (reply('Một phần', done=False), 'Một phần'), (reply(None), '')]:
            with self.subTest(response=response):
                result, calls = self.run_translator([cue(1, '你好')], [response])
                self.assertEqual(result['1'], expected)
                self.assertEqual(len(calls), 1)
                self.assertEqual(result.receipts[0]['response'], response)
                if not response['done'] or response['message']['content'] is None:
                    self.assertTrue(result.issues['1'])

    def test_chat_is_checkpointed_before_cancel_sensitive_logging(self):
        saved, returned = [], False
        def request(endpoint, payload=None, **_):
            nonlocal returned
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                returned = True
                return reply('Xin chào.')
            return {}
        def emit(*_):
            if returned:
                raise RuntimeError('cancel marker')
        with patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(RuntimeError, 'cancel marker'):
                providers.OllamaTranslator({'ollama_model': MODEL_NAME}).translate([cue(1, '你好')], {}, emit, on_batch=saved.append)
        self.assertEqual(saved, [{'1': 'Xin chào.'}])
        self.assertEqual(saved[0].receipts[0]['response']['message']['content'], 'Xin chào.')

    def test_oversized_input_is_rejected_without_a_model_chat(self):
        calls = []
        def request(endpoint, payload=None, **_):
            calls.append(endpoint)
            return {'models': [MODEL]} if endpoint == '/api/tags' else {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(ValueError, 'quá dài|chia|giới hạn'):
                providers.OllamaTranslator({'ollama_model': MODEL_NAME}).translate([cue(1, '文' * 9000)], {}, lambda *_: None)
        self.assertNotIn('/api/chat', calls)

    def test_repeat_guard_checkpoints_only_failed_cue_and_continues_without_retry(self):
        saved = []
        result, calls = self.run_translator([cue(1, '你好'), cue(2, '再见')],
            [providers.OllamaHTTPError(500, 'token repeat limit reached'), reply('Tạm biệt.')], on_batch=saved.append)
        self.assertEqual(result, {'1': '', '2': 'Tạm biệt.'})
        self.assertTrue(result.issues['1'])
        self.assertEqual(len(calls), 2)
        self.assertEqual(saved[0].receipts[0]['response']['status'], 500)

    def test_source_language_does_not_change_direct_recipe_or_source_text(self):
        for language, text in [('de', 'Guten Tag.'), ('es', 'Cierra la puerta.'), ('ru', 'Привет.'),
                               ('ar', 'مرحبا'), ('ja', 'こんにちは'), ('ko', '안녕하세요')]:
            row = dict(cue(1, text), asr_metadata={'language': language})
            with self.subTest(language=language):
                _, calls = self.run_translator([row], [reply('Xin chào.')])
                self.assertTrue(calls[0]['messages'][0]['content'].endswith('\n\n' + text))


class HyMTProjectTests(unittest.TestCase):
    def setUp(self):
        import test_projects
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine

    def test_switch_preserves_manual_text_take_history_and_automatic_audio(self):
        from test_workflow import tone
        project = self.fixture.create(new_project=True)
        identity = project['id']
        self.engine.dispatch({'action': 'run', 'job_id': identity})
        self.engine.dispatch({'action': 'edit_segment', 'job_id': identity, 'segment_id': '0', 'text': 'Bản sửa tay.'})
        take = self.fixture.root / 'take.wav'
        tone(take, .1)
        self.engine.dispatch({'action': 'import_artifact', 'job_id': identity, 'stage': 'synthesize',
                              'segment_id': '0', 'path': str(take)})
        before = self.engine.jobs.load(identity)
        audio = {row['audio_path']: hashlib.sha256(Path(row['audio_path']).read_bytes()).hexdigest()
                 for row in before['segments']}
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('switch must stay offline')):
            self.engine.dispatch({'action': 'update_project', 'job_id': identity, 'settings': {'ollama_model': MODEL_NAME}})
        after = self.engine.jobs.load(identity)
        self.assertEqual(after['settings']['ollama_model'], MODEL_NAME)
        self.assertEqual(after['segments'][0], before['segments'][0])
        self.assertTrue(after['segments'][1]['translation_stale'])
        self.assertEqual(after['segments'][1]['translation'], before['segments'][1]['translation'])
        self.assertEqual(after['segments'][1]['audio_path'], before['segments'][1]['audio_path'])
        self.assertEqual(after['exports'], before['exports'])
        for path, checksum in audio.items():
            self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), checksum)
        self.assertEqual(self.fixture.calls['translate'], 1)

    def test_pause_and_resume_checkpoint_each_plain_response_and_prompt_identity(self):
        project = self.fixture.create(new_project=True)
        identity = project['id']
        self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'transcribe'})
        self.engine.dispatch({'action': 'update_project', 'job_id': identity, 'settings': {'ollama_model': MODEL_NAME}})
        marker = self.fixture.root / 'pause-hy'
        requests = []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/version':
                return {'version': '0.40.16'}
            if endpoint == '/api/ps':
                return {'models': [dict(MODEL, size_vram=1_000_000)]}
            if endpoint == '/api/chat':
                requests.append(copy.deepcopy(payload))
                if len(requests) == 1:
                    marker.touch()
                return reply('Lời dịch ' + str(len(requests)) + '.')
            return {}
        with patch.object(providers, 'OllamaTranslator', REAL_TRANSLATOR), \
             patch.object(providers, 'translation_identity', REAL_IDENTITY), \
             patch.object(providers, 'ollama_request', side_effect=request):
            paused = self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'translate', 'pause_path': str(marker)})
            self.assertEqual(paused['status'], 'paused')
            saved = self.engine.jobs.load(identity)
            self.assertEqual(saved['segments'][0]['translation'], 'Lời dịch 1.')
            self.assertEqual(saved['segments'][0]['translation_prompt_version'], 'hy-mt-direct-1')
            self.assertEqual(saved['translation_identity']['prompt_version'], 'hy-mt-direct-1')
            receipts = Path(saved['artifacts']['translation_responses']).read_text(encoding='utf-8')
            self.assertIn('Lời dịch 1.', receipts)
            marker.unlink()
            done = self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'translate'})
        self.assertEqual(done['stages']['translate']['status'], 'ready')
        self.assertEqual([row['translation'] for row in done['segments']], ['Lời dịch 1.', 'Lời dịch 2.'])
        self.assertEqual(len(requests), 2)
        self.assertNotIn('Line 0', requests[1]['messages'][0]['content'])


if __name__ == '__main__':
    unittest.main()
