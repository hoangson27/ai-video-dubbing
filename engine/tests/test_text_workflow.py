import copy
import hashlib
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.jobs import read_json
from dubbing.pipeline import Cancelled


class CleanTextWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine

    def project(self, complete=False):
        project = self.fixture.create(new_project=True)
        request = {'action': 'run', 'job_id': project['id']}
        if not complete:
            request['stop_after'] = 'translate'
        self.engine.dispatch(request)
        return self.engine.jobs.load(project['id'])

    def test_readonly_view_reports_untranslated_words_without_model_or_disk_write(self):
        job = self.project()
        job['segments'][1]['translation'] = 'Chúng ta sẽ煎个十秒钟.'
        self.engine.jobs.save(job)
        manifest = self.engine.jobs.directory(job['id']) / 'project.json'
        before = manifest.read_bytes()
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('read must not contact model')):
            view = self.engine.dispatch({'action': 'get_job', 'job_id': job['id']})
        self.assertEqual(manifest.read_bytes(), before)
        self.assertEqual(view['text_quality_summary']['processed'], 2)
        self.assertEqual(view['text_quality_summary']['blocked'], 1)
        self.assertEqual(view['segments'][1]['speech_quality']['status'], 'blocked')

    def test_whole_range_is_checked_before_any_voice_model_or_existing_wav_changes(self):
        job = self.project(complete=True)
        first = Path(job['segments'][0]['audio_path'])
        before = first.read_bytes()
        job['segments'][1]['translation'] = 'Chúng ta sẽ煎个十秒钟.'
        with patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('preflight must run first')):
            with self.assertRaisesRegex(ValueError, '1'):
                self.engine.stage_synthesize(job)
        self.assertEqual(first.read_bytes(), before)

    def test_direct_mux_cannot_publish_cached_audio_with_known_missing_words(self):
        job = self.project(complete=True)
        job['segments'][1]['translation'] = 'Chúng ta sẽ煎个十秒钟.'
        before = copy.deepcopy(job['exports'])
        with patch.object(self.engine, 'publish', side_effect=AssertionError('preflight must prevent publishing')):
            with self.assertRaisesRegex(ValueError, '1'):
                self.engine.stage_mux(job)
        self.assertEqual(job['exports'], before)

    def test_repair_changes_only_selected_nonmanual_cue_and_keeps_good_wav(self):
        job = self.project(complete=True)
        good, bad = job['segments']
        good['translation_manual'] = True
        good_before = copy.deepcopy(good)
        wav = Path(good['audio_path'])
        checksum = hashlib.sha256(wav.read_bytes()).hexdigest()
        bad['translation'] = '中文没有翻译'
        self.engine.jobs.save(job)
        calls = []

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None, **kwargs):
                calls.append(dict(existing or {}))
                batch = providers.TranslationBatch({'1': 'Bản dịch đã sửa.'})
                if on_batch:
                    on_batch(batch)
                return providers.TranslationBatch(dict(existing or {}, **batch))

        with patch.object(providers, 'OllamaTranslator', Translator):
            result = self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id']})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], {'0': good['translation']})
        self.assertEqual(result['segments'][0]['translation'], good_before['translation'])
        self.assertEqual(result['segments'][0]['audio_path'], good_before['audio_path'])
        self.assertTrue(result['segments'][0]['translation_manual'])
        self.assertEqual(hashlib.sha256(wav.read_bytes()).hexdigest(), checksum)
        self.assertEqual(result['segments'][1]['translation'], 'Bản dịch đã sửa.')
        self.assertIsNone(result['segments'][1].get('audio_path'))
        self.assertEqual(result['text_quality_summary']['blocked'], 0)

    def test_repair_rejects_unknown_duplicate_and_manual_selection_before_provider(self):
        job = self.project()
        job['segments'][0]['translation_manual'] = True
        self.engine.jobs.save(job)
        for ids in (['missing'], ['1', '1'], ['0']):
            with self.subTest(ids=ids), patch.object(providers, 'OllamaTranslator', side_effect=AssertionError('invalid selection')):
                with self.assertRaises(ValueError):
                    self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id'], 'segment_ids': ids})

    def test_profile_validation_and_spoken_only_edit_preserve_translation_and_manual_take(self):
        job = self.project(complete=True)
        row = job['segments'][0]
        row['translation_manual'] = True
        row['audio_manual'] = True
        original_audio = row['audio_path']
        self.engine.jobs.save(job)
        profile = {'version': 1, 'topic': '', 'terms': [
            {'source': 'Line', 'translation': 'Việt', 'spoken': 'Việt Nam', 'source_ids': ['0'], 'status': 'confirmed'},
        ]}
        result = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'text_profile': profile}})
        self.assertEqual(result['options']['text_profile']['terms'][0]['spoken'], 'Việt Nam')
        self.assertEqual(result['segments'][0]['translation'], row['translation'])
        self.assertEqual(result['segments'][0]['audio_path'], original_audio)
        self.assertTrue(result['segments'][0]['audio_manual'])

    def test_asr_rerun_keeps_manual_translation_for_identical_source_and_timing(self):
        job = self.project(complete=True)
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0', 'text': 'Bản sửa tay.'})
        self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'settings': {'whisper_model': 'medium'}})
        result = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'transcribe'})
        self.assertEqual(result['segments'][0]['translation'], 'Bản sửa tay.')
        self.assertTrue(result['segments'][0]['translation_manual'])

    def test_repair_raw_response_is_retained_as_artifact(self):
        job = self.project()
        job['segments'][1]['translation'] = '中文'
        self.engine.jobs.save(job)

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None, **kwargs):
                receipt = {'ids': ['1'], 'request': {'model': 'fixture'}, 'response': {'message': {'content': '{"1":"Lời mới."}'}}}
                batch = providers.TranslationBatch({'1': 'Lời mới.'}, receipts=[receipt])
                on_batch(batch)
                return providers.TranslationBatch(dict(existing or {}, **batch), receipts=[receipt])

        with patch.object(providers, 'OllamaTranslator', Translator):
            result = self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id']})
        receipt = Path(result['artifacts']['translation_responses'])
        self.assertTrue(receipt.is_file())
        saved = read_json(receipt)
        self.assertEqual(len(saved['responses']), 1)
        self.assertEqual(saved['responses'][0]['response']['message']['content'], '{"1":"Lời mới."}')

    def test_profile_proposal_resumes_saved_windows_without_self_confirming(self):
        job = self.project()
        job['segments'] = [{'id': str(i), 'text': f'Example name {i}', 'start': i * .05, 'end': i * .05 + .04}
                           for i in range(25)]
        self.engine.jobs.save(job)
        marker = self.fixture.root / 'pause-profile'
        calls = []

        def propose(rows, settings, emit, *, on_result=None):
            calls.append([row['id'] for row in rows])
            if len(calls) == 1:
                marker.touch()
            return {'version': 1, 'topic': 'Ví dụ', 'terms': [
                {'source': rows[0]['text'], 'translation': 'Tên mẫu', 'spoken': '',
                 'source_ids': [rows[0]['id']], 'status': 'proposed'}]}

        with patch('dubbing.text_profile.propose_profile_window', side_effect=propose):
            paused = self.engine.dispatch({'action': 'propose_text_profile', 'job_id': job['id'], 'pause_path': str(marker)})
            self.assertEqual(paused['status'], 'paused')
            self.assertEqual(paused['text_profile_proposal']['completed'], 1)
            marker.unlink()
            done = self.engine.dispatch({'action': 'propose_text_profile', 'job_id': job['id']})
        state = done['text_profile_proposal']
        self.assertEqual(len(calls), state['total'])
        self.assertEqual(state['completed'], state['total'])
        self.assertTrue(all(term['status'] == 'proposed' for term in state['profile']['terms']))
        self.assertNotIn('text_profile', done['options'])
        self.assertNotIn('results', state)

    def test_repair_resume_skips_saved_group_even_when_its_output_still_needs_fixing(self):
        job = self.project()
        job['segments'].append({'id': '2', 'text': 'A third source.', 'start': 1.1, 'end': 1.5, 'translation': '未翻译'})
        job['segments'][1]['translation'] = '没有翻译'
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        job['stages']['translate'].update(key=job['translation_key'], completed=3, total=3)
        self.engine.jobs.save(job)
        marker = self.fixture.root / 'pause-repair'
        calls = []

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None, **kwargs):
                result = dict(existing or {})
                for row in segments:
                    if row['id'] not in result:
                        calls.append(row['id'])
                        value = '仍未翻译' if row['id'] == '1' else 'Lời thứ ba.'
                        result[row['id']] = value
                        if len(calls) == 1:
                            marker.touch()
                        on_batch(providers.TranslationBatch({row['id']: value}))
                return result

        with patch.object(providers, 'OllamaTranslator', Translator):
            paused = self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id'], 'pause_path': str(marker)})
            self.assertEqual(paused['status'], 'paused')
            self.assertEqual(paused['translation_repair']['completed_ids'], ['1'])
            marker.unlink()
            self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'speed': 1.1}})
            done = self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id']})
        self.assertEqual(calls, ['1', '2'])
        self.assertEqual(done['segments'][1]['translation'], '仍未翻译')
        self.assertTrue(done['translation_repair']['done'])
        self.assertEqual(done['text_quality_summary']['blocked'], 1)

    def test_known_compact_prompt_upgrade_preserves_legacy_receipt_without_hidden_retranslation(self):
        old = {'provider': 'ollama', 'model': 'fixture', 'digest': 'same-weights', 'prompt_version': 'vi-dubbing-2'}
        new = dict(old, prompt_version='vi-dubbing-3')
        with patch.object(providers, 'translation_identity', return_value=old):
            job = self.project()
        with patch.object(providers, 'translation_identity', return_value=new), \
                patch.object(providers, 'OllamaTranslator', side_effect=AssertionError('unchanged cues must not retranslate')):
            result = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        self.assertEqual(result['translation_identity'], old)
        self.assertEqual(result['translation_key'], job['translation_key'])

    def test_partial_repair_under_incompatible_model_does_not_bless_untouched_automatic_text(self):
        job = self.project()
        job['segments'][1]['translation'] = '没有翻译'
        self.engine.jobs.save(job)
        changed = {'provider': 'ollama', 'model': 'different', 'digest': 'new', 'prompt_version': 'unknown'}

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, **kwargs):
                return {'1': 'Đã sửa lời.'}

        with patch.object(providers, 'translation_identity', return_value=changed), \
                patch.object(providers, 'OllamaTranslator', Translator):
            result = self.engine.dispatch({'action': 'repair_translations', 'job_id': job['id'], 'segment_ids': ['1']})
        self.assertTrue(result['segments'][0]['translation_stale'])
        self.assertFalse(result['segments'][1]['translation_stale'])
        self.assertEqual(result['stages']['translate']['status'], 'stale')
        self.assertEqual(result['translation_identity'], job['translation_identity'])

    def test_source_edit_clears_proposals_and_preserves_unrelated_scene_translation(self):
        job = self.project()
        job['segments'][1].update(start=1.6, end=1.9)
        job['text_profile_proposal'] = {'key': 'old', 'profile': {'version': 1, 'topic': '', 'terms': []},
                                        'completed': 1, 'total': 1, 'results': [{}]}
        job['translation_repair'] = {'key': 'old', 'ids': ['0'], 'completed_ids': [], 'done': False}
        self.engine.jobs.save(job)
        result = self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'], 'segment_id': '0',
                                       'text': 'Changed source.', 'start': 0, 'end': .4})
        self.assertIsNone(result.get('text_profile_proposal'))
        self.assertIsNone(result.get('translation_repair'))
        self.assertTrue(result['segments'][0]['translation_stale'])
        self.assertFalse(result['segments'][1].get('translation_stale'))

    def test_legacy_list_and_open_share_local_quality_count_without_sdk_or_model(self):
        job = self.project()
        job['segments'][1]['translation'] = '未翻译'
        self.engine.jobs.save(job)
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('read calls model')), \
                patch.object(providers, 'vieneu_text_preflight', side_effect=AssertionError('read loads SDK')):
            listed = self.engine.jobs.list()[0]
            opened = self.engine.jobs.view(self.engine.jobs.load(job['id']))
        self.assertEqual(listed['review_count'], opened['review_count'])
        self.assertEqual(listed['text_quality_summary'], opened['text_quality_summary'])
        self.assertEqual(listed['text_quality_summary']['blocked'], 1)

    def test_single_retranslation_commits_raw_response_before_cancel_boundary(self):
        job = self.project()
        marker = self.fixture.root / 'single-cancel'
        self.engine.cancel_path = marker

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, **kwargs):
                result = providers.TranslationBatch({'1': 'Lời mới đã nhận.'}, receipts=[
                    {'ids': ['1'], 'request': {'model': 'fixture'}, 'response': {'done': True}}])
                marker.touch()
                if kwargs.get('on_batch'):
                    kwargs['on_batch'](result)
                return result

        with patch.object(providers, 'OllamaTranslator', Translator):
            with self.assertRaises(Cancelled):
                self.engine.dispatch({'action': 'retranslate_segment', 'job_id': job['id'], 'segment_id': '1'})
        persisted = self.engine.jobs.load(job['id'])
        self.assertEqual(persisted['segments'][1]['translation'], 'Lời mới đã nhận.')
        self.assertEqual(persisted['segments'][1]['translation_prompt_version'], providers.translation_prompt_version(self.engine.settings))
        self.assertTrue(Path(persisted['artifacts']['translation_responses']).is_file())


if __name__ == '__main__':
    unittest.main()
