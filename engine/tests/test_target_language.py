import copy
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.pipeline import job_options


class TargetLanguageTests(unittest.TestCase):
    def test_default_target_is_vietnamese_and_unsupported_target_is_rejected(self):
        self.assertEqual(job_options({}).get('target_language'), 'vi')
        for value in ('en', 'zh', '', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                job_options({'target_language': value})

    def test_old_project_view_defaults_without_rewriting_or_invalidating_translation(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        job = fixture.engine.jobs.load(project['id'])
        job['options'].pop('target_language', None)
        signature = fixture.engine.stage_key(job, 'translate')
        fixture.engine.jobs.save(job)
        manifest = Path(project['directory']) / 'project.json'
        before = manifest.read_bytes()
        result = fixture.engine.dispatch({'action': 'get_job', 'job_id': project['id']})
        self.assertEqual(result['options'].get('target_language'), 'vi')
        self.assertEqual(manifest.read_bytes(), before)
        job['options']['target_language'] = 'vi'
        self.assertEqual(fixture.engine.stage_key(job, 'translate'), signature)

    def test_invalid_target_update_preserves_project_configuration(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        job = fixture.engine.jobs.load(project['id'])
        before = copy.deepcopy(job)
        with self.assertRaises(ValueError):
            fixture.engine.update_project(job, {'options': {'target_language': 'zh', 'speed': 1.1}})
        self.assertEqual(job, before)

    def test_resume_reuses_flagged_foreign_checkpoint_and_preserves_manual_line_and_audio(self):
        for text in ('robe bleue', '— Where are you going?'):
            with self.subTest(text=text):
                fixture = test_projects.ProjectTests()
                fixture.setUp()
                try:
                    project = fixture.create()
                    fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
                    job = fixture.engine.jobs.load(project['id'])
                    good, flagged = job['segments']
                    good['translation_manual'] = True
                    audio = Path(good['audio_path'])
                    original_audio = audio.read_bytes()
                    flagged.update(translation=text, translation_error='Cần kiểm tra ngôn ngữ',
                                   translation_needs_review=True, translation_stale=False, audio_path=None, audio_key=None)
                    job.update(status='failed', stage='synthesize')
                    fixture.engine.persist_translation(job)
                    fixture.engine.jobs.save(job)
                    self.assertTrue(fixture.engine.valid_stage(job, 'translate'))
                    with patch.object(providers, 'transcribe', side_effect=AssertionError('ASR reran')):
                        if text.startswith('—'):
                            with self.assertRaisesRegex(ValueError, '1'):
                                fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
                            result = fixture.engine.jobs.view(fixture.engine.jobs.load(project['id']))
                            self.assertEqual(result['status'], 'failed')
                        else:
                            result = fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
                            self.assertEqual(result['status'], 'completed')
                    self.assertEqual(result['options']['target_language'], 'vi')
                    self.assertEqual(result['segments'][1]['translation'], text)
                    self.assertTrue(result['segments'][1]['translation_error'])
                    self.assertTrue(result['segments'][0]['translation_manual'])
                    self.assertEqual(result['segments'][0]['audio_path'], str(audio))
                    self.assertEqual(audio.read_bytes(), original_audio)
                    self.assertEqual(fixture.calls, {'translate': 1, 'tts': 2 if text.startswith('—') else 3})
                finally:
                    fixture.doCleanups()

    def test_direct_mux_preserves_old_export_and_blocks_new_untranslated_subtitles(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = fixture.engine.jobs.load(project['id'])
        job['segments'][1].update(translation='穿著一件', translation_error='Không phải tiếng Việt')
        fixture.engine.persist_translation(job)
        fixture.engine.jobs.save(job)
        exports = len(job['exports'])
        old_output = Path(job['output'])
        before = old_output.read_bytes()
        with self.assertRaisesRegex(ValueError, '1'):
            fixture.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'mux', 'force': True})
        result = fixture.engine.jobs.view(fixture.engine.jobs.load(job['id']))
        self.assertEqual(len(result['exports']), exports)
        self.assertEqual(old_output.read_bytes(), before)
        self.assertTrue(result['segments'][1]['translation_error'])

    def test_explicit_regeneration_rejects_known_foreign_text_before_tts(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = fixture.engine.jobs.load(project['id'])
        text = 'qui comptent pour moi.'
        job['segments'][1].update(text=text, translation=text, translation_error='Câu tiếng Pháp')
        job['translation_key'] = fixture.engine.stage_key(job, 'translate')
        job['stages']['translate']['key'] = job['translation_key']
        fixture.engine.persist_translation(job)
        fixture.engine.jobs.save(job)
        previous = job['segments'][1]['audio_path']
        before = Path(previous).read_bytes()
        with patch.object(providers.VieNeuSpeech, 'synthesize', side_effect=AssertionError('Foreign text reached TTS')):
            with self.assertRaisesRegex(ValueError, 'fr'):
                fixture.engine.dispatch({'action': 'regenerate_segment', 'job_id': project['id'], 'segment_id': '1'})
        result = fixture.engine.jobs.load(project['id'])
        self.assertEqual(result['segments'][1]['audio_path'], previous)
        self.assertEqual(Path(previous).read_bytes(), before)
        self.assertTrue(result['segments'][1]['translation_error'])
