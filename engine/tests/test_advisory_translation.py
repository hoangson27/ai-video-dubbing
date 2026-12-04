import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers


class AdvisoryTranslationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine

    def project(self, *, complete=False):
        project = self.fixture.create(new_project=True)
        request = {'action': 'run', 'job_id': project['id']}
        if not complete:
            request['stop_after'] = 'transcribe'
        self.engine.dispatch(request)
        return self.engine.jobs.load(project['id'])

    def test_foreign_output_is_retained_with_original_timings_but_blocks_new_speech(self):
        job = self.project()
        timings = [(row['id'], row['start'], row['end']) for row in job['segments']]
        calls = []
        raw = '  Where are you going?  '

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None):
                calls.append(dict(existing or {}))
                values = {'0': raw, '1': 'Đây là tiếng Việt.'}
                if on_batch:
                    on_batch(values)
                return values

        with patch.object(providers, 'OllamaTranslator', Translator):
            with self.assertRaisesRegex(ValueError, '0'):
                self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        done = self.engine.jobs.view(self.engine.jobs.load(job['id']))
        self.assertEqual(done['status'], 'failed')
        self.assertEqual(done['stage'], 'synthesize')
        self.assertEqual(calls, [{}])
        self.assertEqual([(row['id'], row['start'], row['end']) for row in done['segments']], timings)
        self.assertEqual(done['segments'][0]['translation'], raw)
        self.assertTrue(done['segments'][0].get('translation_error'))
        self.assertTrue(done['segments'][0]['translation_needs_review'])
        self.assertFalse(done['segments'][1].get('translation_error'))
        artifact = json.loads(Path(done['artifacts']['translation']).read_text(encoding='utf-8'))
        self.assertEqual(artifact['segments'][0]['translation'], raw)
        self.assertTrue(artifact['segments'][0]['translation_error'])
        self.assertTrue(self.engine.valid_stage(self.engine.jobs.load(job['id']), 'translate'))
        self.assertTrue(done['segments'][0]['speech_quality']['blockers'])
        self.assertEqual(self.fixture.calls['tts'], 0)
        for stage in ('synthesize', 'align', 'mux'):
            self.assertFalse(self.engine.valid_stage(self.engine.jobs.load(job['id']), stage), stage)

    def test_warning_does_not_invalidate_saved_stage_audio_or_export(self):
        job = self.project(complete=True)
        job['segments'][0].update(translation_error='QA: cần rà soát', translation_needs_review=True)
        audio = Path(job['segments'][0]['audio_path'])
        before = audio.read_bytes()
        self.engine.jobs.save(job)
        for stage in ('translate', 'synthesize', 'align', 'mux'):
            self.assertTrue(self.engine.valid_stage(job, stage), stage)
        with patch.object(providers, 'OllamaTranslator', side_effect=AssertionError('warning retried translation')):
            done = self.engine.dispatch({'action': 'export', 'job_id': job['id']})
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(audio.read_bytes(), before)
        self.assertEqual(done['segments'][0]['translation_error'], 'QA: cần rà soát')

    def test_flagged_saved_output_is_reused_and_only_pending_cue_is_translated(self):
        job = self.project()
        job['segments'][0].update(translation='robe bleue', translation_error='Cần kiểm tra tiếng Pháp',
                                  translation_stale=False, translation_needs_review=True)
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        self.engine.jobs.save(job)
        seen = []
        original = providers.OllamaTranslator.translate

        def translate(translator, segments, options, emit, **kwargs):
            seen.append(dict(kwargs.get('existing') or {}))
            return original(translator, segments, options, emit, **kwargs)

        with patch.object(providers.OllamaTranslator, 'translate', translate):
            done = self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        self.assertEqual(seen, [{'0': 'robe bleue'}])
        self.assertEqual(done['segments'][0]['translation'], 'robe bleue')
        self.assertTrue(done['segments'][0].get('translation_error'))
        self.assertEqual(done['status'], 'completed')

    def test_manual_edit_import_and_retranslation_accept_foreign_output_as_warning(self):
        for action in ('edit_segment', 'import_artifact', 'retranslate_segment'):
            with self.subTest(action=action):
                job = self.project(complete=True)
                job['segments'][0].update(translation='Where are you going?', translation_error='Đã báo cần kiểm tra')
                self.engine.jobs.save(job)
                request = {'action': action, 'job_id': job['id'], 'segment_id': '0', 'text': 'Where are you going?'}
                if action == 'import_artifact':
                    source = self.fixture.root / 'foreign.json'
                    source.write_text(json.dumps([{'id': '0', 'translation': 'Where are you going?'}]), encoding='utf-8')
                    request.update(stage='translate', path=str(source))
                if action == 'retranslate_segment':
                    with patch.object(providers.OllamaTranslator, 'translate', return_value={'0': 'Where are you going?'}):
                        done = self.engine.dispatch(request)
                else:
                    done = self.engine.dispatch(request)
                self.assertEqual(done['segments'][0]['translation'], 'Where are you going?')
                self.assertTrue(done['segments'][0].get('translation_error'))
                self.assertEqual(done['stages']['translate']['status'], 'ready')

    def test_regeneration_and_audio_import_are_not_blocked_by_quality_flag(self):
        job = self.project(complete=True)
        job['segments'][0].update(translation_error='QA: cần kiểm tra', translation_needs_review=True)
        self.engine.jobs.save(job)
        regenerated = self.engine.dispatch({'action': 'regenerate_segment', 'job_id': job['id'], 'segment_id': '0'})
        self.assertTrue(Path(regenerated['segments'][0]['audio_path']).is_file())
        self.assertTrue(regenerated['segments'][0].get('translation_error'))
        imported = self.engine.dispatch({'action': 'import_artifact', 'job_id': job['id'], 'stage': 'synthesize',
                                        'segment_id': '0', 'path': regenerated['segments'][0]['audio_path']})
        self.assertTrue(imported['segments'][0]['audio_manual'])

    def test_language_checker_unavailable_is_an_advisory_warning(self):
        job = self.project()
        with patch.object(providers, 'translation_issue', side_effect=providers.LanguageValidationUnavailable('Thiết lập tự động')):
            done = self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        self.assertEqual(done['status'], 'completed')
        self.assertTrue(all(row.get('translation_error') for row in done['segments']))

    def test_missing_legacy_output_is_not_promoted_to_a_completed_empty_translation(self):
        job = self.project()
        job['segments'][0].update(translation=None, translation_error='Lượt cũ không có kết quả')
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        self.engine.jobs.save(job)
        seen = []
        original = providers.OllamaTranslator.translate

        def translate(translator, segments, options, emit, **kwargs):
            seen.append(dict(kwargs.get('existing') or {}))
            return original(translator, segments, options, emit, **kwargs)

        with patch.object(providers.OllamaTranslator, 'translate', translate):
            done = self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        self.assertEqual(seen, [{}])
        self.assertEqual(done['segments'][0]['translation'], 'Việt 0')
        self.assertFalse(done['segments'][0].get('translation_error'))

    def test_detector_runtime_failure_is_advisory_but_cancel_and_invalid_target_are_not_swallowed(self):
        job = self.project()
        with patch.object(providers, 'translation_issue', side_effect=RuntimeError('detector computation failed')):
            done = self.engine.dispatch({'action': 'run', 'job_id': job['id']})
        self.assertEqual(done['status'], 'completed')
        self.assertTrue(all(row.get('translation_error') for row in done['segments']))
        from dubbing.pipeline import Cancelled, Paused
        for error in (Cancelled('cancelled'), Paused('paused')):
            with self.subTest(error=type(error).__name__), patch.object(providers, 'translation_issue', side_effect=error):
                with self.assertRaises(type(error)):
                    self.engine.translation_warning('source', 'text')
        with self.assertRaises(ValueError):
            self.engine.translation_warning('source', 'text', 'en')

    def test_changed_flagged_translation_does_not_reuse_an_old_selected_recording(self):
        job = self.project(complete=True)
        self.engine.dispatch({'action': 'import_artifact', 'job_id': job['id'], 'stage': 'synthesize',
                              'segment_id': '0', 'path': job['segments'][0]['audio_path']})
        job = self.engine.jobs.load(job['id'])
        selected = Path(job['segments'][0]['audio_path'])
        before = selected.read_bytes()
        job['segments'][0].update(translation_error='QA: cần rà soát', translation_needs_review=True)
        self.engine.jobs.save(job)

        def changed(_translator, segments, options, emit, *, existing=None, on_batch=None):
            values = {'0': 'Nội dung mới', '1': 'Việt 1'}
            if on_batch:
                on_batch(values)
            return values

        with patch.object(providers.OllamaTranslator, 'translate', changed):
            done = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate', 'force': True})
        self.assertFalse(done['segments'][0]['audio_manual'])
        self.assertIsNone(done['segments'][0]['audio_path'])
        self.assertEqual(selected.read_bytes(), before)
