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

    def test_resume_repairs_foreign_checkpoint_and_preserves_manual_line_and_good_audio(self):
        for rejected in ('穿著一件', 'Áo màu 藍色', '« Ce dont tu as', '— Where are you going?'):
            with self.subTest(rejected=rejected):
                fixture = test_projects.ProjectTests()
                fixture.setUp()
                try:
                    project = fixture.create()
                    fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
                    job = fixture.engine.jobs.load(project['id'])
                    good = job['segments'][0]
                    good['translation_manual'] = True
                    audio = Path(good['audio_path'])
                    original_audio = audio.read_bytes()
                    bad = job['segments'][1]
                    bad.update(translation=rejected, translation_stale=False, audio_path=None, audio_key=None)
                    job.update(status='failed', stage='synthesize')
                    fixture.engine.persist_translation(job)
                    fixture.engine.jobs.save(job)
                    self.assertFalse(fixture.engine.valid_stage(job, 'translate'))
                    with patch.object(providers, 'transcribe', side_effect=AssertionError('ASR reran')):
                        result = fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
                    self.assertEqual(result['status'], 'completed')
                    self.assertEqual(result['options']['target_language'], 'vi')
                    self.assertEqual([row['translation'] for row in result['segments']], ['Việt 0', 'Việt 1'])
                    self.assertTrue(result['segments'][0]['translation_manual'])
                    self.assertEqual(result['segments'][0]['audio_path'], str(audio))
                    self.assertEqual(audio.read_bytes(), original_audio)
                    # The repaired line matches its original text, so its existing WAV is reusable too.
                    self.assertEqual(fixture.calls, {'translate': 2, 'tts': 2})
                finally:
                    fixture.doCleanups()

    def test_direct_mux_cannot_publish_an_invalid_old_translation(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = fixture.engine.jobs.load(project['id'])
        job['segments'][1]['translation'] = '穿著一件'
        fixture.engine.persist_translation(job)
        fixture.engine.jobs.save(job)
        exports = len(job['exports'])
        with patch.object(fixture.engine.media, 'mux', side_effect=AssertionError('Invalid subtitles were published')):
            with self.assertRaisesRegex(ValueError, 'translate|dịch'):
                fixture.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'mux', 'force': True})
        self.assertEqual(len(fixture.engine.jobs.load(project['id'])['exports']), exports)

    def test_regenerate_checks_actual_source_before_tts_or_cache_reuse(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        project = fixture.create()
        fixture.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = fixture.engine.jobs.load(project['id'])
        job['segments'][1].update(text='qui comptent pour moi.', translation='qui comptent pour moi.')
        job['translation_key'] = fixture.engine.stage_key(job, 'translate')
        job['stages']['translate']['key'] = job['translation_key']
        fixture.engine.persist_translation(job)
        fixture.engine.jobs.save(job)
        with patch.object(providers.VieNeuSpeech, 'synthesize', side_effect=AssertionError('Foreign source copy reached TTS')):
            with self.assertRaisesRegex(ValueError, 'đoạn 1.*tiếng Pháp'):
                fixture.engine.dispatch({'action': 'regenerate_segment', 'job_id': project['id'], 'segment_id': '1'})
