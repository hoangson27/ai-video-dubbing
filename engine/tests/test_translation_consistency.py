import copy
import importlib
import importlib.util
import json
import unittest
from unittest.mock import patch

import test_projects
from test_providers import MODEL, chat
from dubbing import providers
from dubbing.jobs import digest, read_json
from dubbing.stages import StageRunner


TRANSLATOR = providers.OllamaTranslator


class ConsistencyHelpersTests(unittest.TestCase):
    def consistency(self):
        self.assertIsNotNone(importlib.util.find_spec('dubbing.consistency'), 'consistency helpers are missing')
        return importlib.import_module('dubbing.consistency')

    def test_empty_preferences_are_omitted_and_nonempty_values_are_bounded_strings(self):
        consistency = self.consistency()
        self.assertEqual(consistency.normalize_consistency_options({'character_names': '  ', 'addressing': '',
                                                                   'pronunciations': '\n'}), {})
        self.assertEqual(consistency.normalize_consistency_options({'character_names': ' Lina = Linh ',
                                                                   'addressing': ' anh/em ', 'other': 'ignored'}),
                         {'character_names': 'Lina = Linh', 'addressing': 'anh/em'})
        for field, limit in [('character_names', 4000), ('addressing', 1000), ('pronunciations', 4000)]:
            with self.subTest(field=field):
                self.assertEqual(consistency.normalize_consistency_options({field: 'x' * limit}), {field: 'x' * limit})
                for value in ['x' * (limit + 1), 3, [], None]:
                    with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                        consistency.normalize_consistency_options({field: value})

    def test_sentence_context_links_fragments_to_original_ids_and_stays_bounded(self):
        consistency = self.consistency()
        rows = [{'id': 'before', 'text': 'When Lina', 'start': 0, 'end': 1},
                {'id': 'target', 'text': 'arrives tomorrow.', 'start': 1.1, 'end': 2},
                {'id': 'unrelated', 'text': 'Another scene.', 'start': 9, 'end': 10}]
        original = copy.deepcopy(rows)
        groups = consistency.sentence_context(rows, ['target'])
        self.assertEqual(groups, [{'ids': ['before', 'target'], 'cues': [
            {'id': 'before', 'text': 'When Lina'}, {'id': 'target', 'text': 'arrives tomorrow.'}]}])
        self.assertEqual(rows, original)
        long = [{'id': str(i), 'text': 'x' * 20_000, 'start': i, 'end': i + 1} for i in range(80)]
        groups = consistency.sentence_context(long, [str(i) for i in range(80)])
        self.assertLessEqual(sum(len(cue['text']) for group in groups for cue in group['cues']), 2400)
        self.assertLessEqual(len(groups), 4)
        self.assertEqual(long[0]['text'], 'x' * 20_000)

    def test_nonempty_translation_profile_changes_key_without_migrating_legacy_or_pronunciation(self):
        job = {'segments': [{'id': 'a', 'text': 'Hello', 'start': 0, 'end': 1}],
               'options': {'style': '', 'glossary': ''}}
        identity = {'model': 'fixture'}
        legacy = digest('translation-v3', [('a', 'Hello')], '', '', identity)
        self.assertEqual(StageRunner.translation_signature(job, identity), legacy)
        job['options'].update(character_names='', addressing=' ', pronunciations='Lina = Li na')
        self.assertEqual(StageRunner.translation_signature(job, identity), legacy)
        job['options']['character_names'] = 'Lina = Linh'
        self.assertNotEqual(StageRunner.translation_signature(job, identity), legacy)
        names = StageRunner.translation_signature(job, identity)
        job['options']['addressing'] = 'anh/em'
        self.assertNotEqual(StageRunner.translation_signature(job, identity), names)

    def test_offline_identity_does_not_hide_changed_sampling_policy(self):
        runner = StageRunner()
        runner.settings = {'translation_repeat_penalty': 1.1}
        saved = {'provider': 'ollama', 'model': 'qwen2.5:3b', 'prompt_version': providers.TRANSLATION_PROMPT_VERSION,
                 'digest': 'old-digest'}
        current = dict(saved, digest=None, repeat_penalty=1.1)
        with patch.object(providers, 'translation_identity', return_value=current):
            self.assertEqual(runner.effective_translation_identity({'translation_identity': saved}), current)


class ConsistentPromptTests(unittest.TestCase):
    def test_one_pass_has_profile_duration_and_neighbor_translations_on_both_sides(self):
        rows = [{'id': 'a', 'text': 'When Lina', 'start': 0, 'end': 1},
                {'id': 'b', 'text': 'arrives tomorrow.', 'start': 1.1, 'end': 2},
                {'id': 'c', 'text': 'Welcome her.', 'start': 2.1, 'end': 3}]
        original = copy.deepcopy(rows)
        requests = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                return chat({'b': '  tới vào ngày mai.  '})
            return {}

        options = {'character_names': 'Lina = Linh', 'addressing': 'anh/em', 'pronunciations': 'Linh = Lin'}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = TRANSLATOR({'ollama_model': 'qwen2.5:3b'}).translate(rows, options, lambda *_: None, target_id='b',
                                             existing={'a': 'Khi Linh', 'b': 'OLD TARGET', 'c': 'Chào cô ấy.'})
        self.assertEqual(result, {'b': '  tới vào ngày mai.  '})
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]['format']['required'], ['b'])
        prompt = json.loads(requests[0]['messages'][1]['content'])
        self.assertEqual(prompt['context'], [
            {'id': 'a', 'text': 'When Lina', 'translation': 'Khi Linh'},
            {'id': 'c', 'text': 'Welcome her.', 'translation': 'Chào cô ấy.'},
        ])
        self.assertEqual(prompt['consistency_profile'], {'character_names': 'Lina = Linh', 'addressing': 'anh/em'})
        self.assertEqual(prompt['segments'], [{'id': 'b', 'text': 'arrives tomorrow.', 'seconds': 0.9}])
        self.assertNotIn('OLD TARGET', requests[0]['messages'][1]['content'])
        self.assertNotIn('Linh = Lin', requests[0]['messages'][1]['content'])
        self.assertEqual(rows, original)

    def test_long_neighbors_and_saved_translations_do_not_expand_prompt_without_bound(self):
        rows = [{'id': str(i), 'text': 'x' * 20_000, 'start': i, 'end': i + 1} for i in range(30)]
        rows[15]['text'] = 'Hello.'
        requests = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                return chat({'15': 'Chào.'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            TRANSLATOR({'ollama_model': 'qwen2.5:3b'}).translate(rows, {'character_names': 'n' * 4000, 'addressing': 'a' * 1000,
                                           'style': 's' * 500, 'glossary': 'g' * 2500}, lambda *_: None,
                                    target_id='15', existing={str(i): 'v' * 20_000 for i in range(30) if i != 15})
        self.assertEqual(len(requests), 1)
        prompt = json.loads(requests[0]['messages'][1]['content'])
        self.assertLessEqual(sum(len(row['text']) for row in prompt['context']), 960)
        self.assertLess(len(requests[0]['messages'][1]['content']), 14_000)
        self.assertEqual(prompt['segments'][0]['text'], 'Hello.')


class ConsistencyEditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine

    def completed(self):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        return self.engine.jobs.load(project['id'])

    def test_targeted_retranslation_uses_nonstale_neighbors_but_never_reuses_target(self):
        job = self.completed()
        job['segments'][0]['translation'] = 'OLD TARGET'
        job['segments'][1]['translation'] = 'Bản dịch ở phía sau'
        self.engine.jobs.save(job)
        requests = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(json.loads(payload['messages'][1]['content']))
                return chat({'0': 'Bản mới'})
            return {}

        with patch.object(providers, 'OllamaTranslator', TRANSLATOR), patch.object(providers, 'ollama_request', side_effect=request):
            done = self.engine.dispatch({'action': 'retranslate_segment', 'job_id': job['id'], 'segment_id': '0'})
        self.assertEqual([row.get('translation') for row in requests[0]['context']], ['Bản dịch ở phía sau'])
        self.assertEqual(done['segments'][0]['translation'], 'Bản mới')
        job = self.engine.jobs.load(job['id'])
        job['segments'][1]['translation_stale'] = True
        self.engine.jobs.save(job)
        requests.clear()
        with patch.object(providers, 'OllamaTranslator', TRANSLATOR), patch.object(providers, 'ollama_request', side_effect=request):
            self.engine.dispatch({'action': 'retranslate_segment', 'job_id': job['id'], 'segment_id': '0'})
        self.assertFalse(any('translation' in row for row in requests[0]['context']))

    def test_profile_changes_and_removal_invalidate_translation_preserving_manual_values(self):
        job = self.completed()
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0', 'text': 'Giữ bản tay'})
        changed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'],
                                        'options': {'character_names': 'Lina = Linh', 'addressing': 'anh/em'}})
        self.assertEqual(changed['options']['character_names'], 'Lina = Linh')
        self.assertEqual(changed['options']['addressing'], 'anh/em')
        self.assertEqual(changed['stages']['translate']['status'], 'stale')
        self.assertTrue(changed['segments'][1]['translation_stale'])
        self.assertFalse(changed['segments'][0].get('translation_stale'))
        self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        removed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'],
                                        'options': {'character_names': '', 'addressing': ''}})
        self.assertNotIn('character_names', removed['options'])
        self.assertEqual(removed['stages']['translate']['status'], 'stale')
        self.assertEqual(removed['segments'][0]['translation'], 'Giữ bản tay')

    def test_explicit_sampling_change_invalidates_auto_translation_and_keeps_manual_values(self):
        job = self.completed()
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0', 'text': 'Giữ bản tay'})
        changed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'],
                                        'settings': {'translation_repeat_penalty': 1.1}})
        self.assertEqual(changed['stages']['translate']['status'], 'stale')
        self.assertTrue(changed['segments'][1]['translation_stale'])
        self.assertEqual(changed['segments'][0]['translation'], 'Giữ bản tay')
        self.assertFalse(changed['segments'][0].get('translation_stale'))

    def test_explicit_default_sampling_does_not_invalidate_existing_results(self):
        job = self.completed()
        changed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'],
                                        'settings': {'translation_repeat_penalty': 1.05}})
        self.assertEqual(changed['stages']['translate']['status'], 'ready')
        self.assertFalse(any(row.get('translation_stale') for row in changed['segments']))

    def test_pronunciation_change_and_removal_invalidate_speech_only_and_preserve_selected_recording(self):
        job = self.completed()
        self.engine.dispatch({'action': 'import_artifact', 'job_id': job['id'], 'stage': 'synthesize',
                              'segment_id': '0', 'path': job['segments'][0]['audio_path']})
        before = self.engine.jobs.load(job['id'])
        selected = before['segments'][0]['audio_path']
        changed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'],
                                        'options': {'pronunciations': 'Việt = việt'}})
        self.assertEqual(changed['stages']['translate']['status'], 'ready')
        self.assertEqual(changed['stages']['synthesize']['status'], 'stale')
        self.assertTrue(changed['segments'][0]['audio_manual'])
        self.assertEqual(changed['segments'][0]['audio_path'], selected)
        self.assertTrue(changed['segments'][0]['manual_take_needs_confirmation'])
        self.engine.dispatch({'action': 'confirm_manual_take', 'job_id': job['id'], 'segment_id': '0'})
        self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        removed = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'pronunciations': ''}})
        self.assertNotIn('pronunciations', removed['options'])
        self.assertEqual(removed['stages']['synthesize']['status'], 'stale')
        self.assertTrue(removed['segments'][0]['audio_manual'])

    def test_timing_budget_change_is_advisory_and_does_not_stale_or_rewrite_translation(self):
        job = self.completed()
        row = job['segments'][0]
        before = row['translation']
        changed = self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'],
                                        'segment_id': row['id'], 'text': row['text'], 'start': .1, 'end': .3})
        row = changed['segments'][0]
        self.assertEqual(row['translation'], before)
        self.assertFalse(row.get('translation_stale'))
        self.assertTrue(row.get('duration_warning'))
        self.assertEqual(changed['stages']['translate']['status'], 'ready')
        self.assertEqual(changed['stages']['synthesize']['status'], 'ready')
        artifact = read_json(__import__('pathlib').Path(changed['artifacts']['translation']))
        self.assertTrue(artifact['segments'][0].get('duration_warning'))

    def test_source_change_warns_manual_translations_without_erasing_manual_audio(self):
        job = self.completed()
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0', 'text': 'Giữ bản tay'})
        changed = self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'], 'segment_id': '1',
                                        'text': 'Different source', 'start': .5, 'end': .9})
        self.assertEqual(changed['segments'][0]['translation'], 'Giữ bản tay')
        self.assertTrue(changed['segments'][0]['translation_needs_review'])
        self.assertTrue(changed['segments'][1]['translation_stale'])

    def test_fixing_uncertain_asr_text_clears_active_recognition_warning(self):
        job = self.completed()
        job['segments'][0]['asr_warning'] = 'Uncertain recognition'
        job['segments'][0]['asr_metadata'] = {'avg_logprob': -2}
        self.engine.jobs.save(job)
        changed = self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'], 'segment_id': '0',
                                       'text': 'Manually corrected source', 'start': 0, 'end': .4})
        self.assertFalse(changed['segments'][0].get('asr_warning'))


if __name__ == '__main__':
    unittest.main()
