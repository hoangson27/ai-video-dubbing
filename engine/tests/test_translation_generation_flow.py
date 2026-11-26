import unittest
from unittest.mock import patch

import test_projects
from test_providers import MODEL, chat
from dubbing import providers
from dubbing.jobs import read_json

TRANSLATOR = providers.OllamaTranslator


class TranslationGenerationFlowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine

    def interrupted_output(self):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                return dict(chat({}), done_reason='length', message={'content': '{"0":"Xin chào, tôi rất vui được gặp bạn.","1":"unfinished'})
            return {}
        with patch.object(providers, 'OllamaTranslator', TRANSLATOR), patch.object(providers, 'ollama_request', side_effect=request):
            return self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'translate'})

    def test_partial_output_keeps_complete_string_and_persists_review_reason(self):
        done = self.interrupted_output()
        self.assertEqual(done['stages']['translate']['status'], 'ready')
        self.assertEqual(done['segments'][0]['translation'], 'Xin chào, tôi rất vui được gặp bạn.')
        self.assertEqual(done['segments'][1]['translation'], '')
        artifact = read_json(__import__('pathlib').Path(done['artifacts']['translation']))
        for row in artifact['segments']:
            self.assertTrue(row['translation_generation_issue'])
            self.assertEqual(row['translation_error'], row['translation_generation_issue'])
            self.assertTrue(row['translation_needs_review'])

    def test_cached_generation_review_is_not_cleared_without_another_model_call(self):
        done = self.interrupted_output()
        job = self.engine.jobs.load(done['id'])
        original = job['segments'][0]['translation_generation_issue']
        job['stages']['translate']['status'] = 'stale'
        self.engine.jobs.save(job)
        with patch.object(providers, 'OllamaTranslator', TRANSLATOR), patch.object(providers, 'ollama_request', side_effect=AssertionError('must reuse saved outputs')):
            resumed = self.engine.dispatch({'action': 'run', 'job_id': job['id'], 'stop_after': 'translate'})
        self.assertEqual(resumed['segments'][0]['translation_generation_issue'], original)
        self.assertEqual(resumed['segments'][0]['translation_error'], original)
        self.assertTrue(resumed['segments'][0]['translation_needs_review'])

    def test_fresh_retranslation_can_clear_generation_review_even_with_same_string(self):
        done = self.interrupted_output()
        text = done['segments'][0]['translation']
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            return chat({'0': text}) if endpoint == '/api/chat' else {}
        with patch.object(providers, 'OllamaTranslator', TRANSLATOR), patch.object(providers, 'ollama_request', side_effect=request):
            changed = self.engine.dispatch({'action': 'retranslate_segment', 'job_id': done['id'], 'segment_id': '0'})
        row = changed['segments'][0]
        self.assertEqual(row['translation'], text)
        self.assertFalse(row.get('translation_generation_issue'))
        self.assertFalse(row.get('translation_error'))
        self.assertFalse(row.get('translation_needs_review'))


if __name__ == '__main__':
    unittest.main()
