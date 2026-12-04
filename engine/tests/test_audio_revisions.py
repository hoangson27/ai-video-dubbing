import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.jobs import read_json
from dubbing.presentation_jobs import prepare_presentation_preview
from test_workflow import tone


class AudioRevisionTests(unittest.TestCase):
    def test_voice_change_archives_manual_take_and_allows_new_automatic_speech(self):
        take = self.import_take('first.wav')
        self.engine.dispatch({'action': 'update_project', 'job_id': self.job_id, 'options': {'speed': 1.1}})
        job = self.engine.jobs.load(self.job_id)
        self.engine.export(job)
        row = job['segments'][0]
        self.assertFalse(row['audio_manual'])
        self.assertNotEqual(row['audio_path'], take)
        self.assertIn(take, [entry['audio_path'] for entry in row['manual_takes']])
        self.assertTrue(Path(take).is_file())

    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.engine = fixture.engine
        project = fixture.create(copy_source=True)
        self.job_id = project['id']
        self.engine.dispatch({'action': 'run', 'job_id': self.job_id})
        self.job = self.engine.jobs.load(self.job_id)

    def edit_translation(self, text):
        self.engine.dispatch({'action': 'edit_segment', 'job_id': self.job_id, 'segment_id': '0', 'text': text})
        self.job = self.engine.jobs.load(self.job_id)

    def import_take(self, name):
        path = self.fixture.root / name
        tone(path, .1)
        self.engine.dispatch({'action': 'import_artifact', 'job_id': self.job_id, 'stage': 'synthesize',
                              'segment_id': '0', 'path': str(path)})
        self.job = self.engine.jobs.load(self.job_id)
        return self.job['segments'][0]['audio_path']

    def stale_reading(self):
        self.edit_translation('Chào John Smith.')
        self.engine.export(self.job)
        row = self.job['segments'][0]
        self.job['options']['pronunciations'] = 'John Smith = Giôn'
        return row['audio_path'], self.job['artifacts']['dubbed']

    def test_current_preview_and_direct_mux_reject_stale_spoken_input(self):
        self.stale_reading()
        with patch.object(self.engine.media, 'mux', side_effect=AssertionError('stale mix')):
            with self.assertRaisesRegex(ValueError, 'đồng bộ'):
                prepare_presentation_preview(self.engine, self.job, {})
            with self.assertRaisesRegex(ValueError, 'đồng bộ'):
                self.engine.stage_mux(self.job)

    def test_export_rebuilds_only_affected_voice_and_alignment(self):
        old_voice, old_alignment = self.stale_reading()
        good_voice = self.job['segments'][1]['audio_path']
        original_export = self.job['output']
        self.engine.export(self.job)
        self.assertNotEqual(self.job['segments'][0]['audio_path'], old_voice)
        self.assertEqual(self.job['segments'][0]['spoken_text'], 'Chào Giôn.')
        self.assertEqual(self.job['segments'][1]['audio_path'], good_voice)
        self.assertNotEqual(self.job['artifacts']['dubbed'], old_alignment)
        for path in (old_voice, old_alignment, original_export):
            self.assertTrue(Path(path).is_file())

    def test_manual_take_requires_explicit_confirmation_after_reading_changes(self):
        self.edit_translation('Chào John Smith.')
        take = self.import_take('first.wav')
        self.job['options']['pronunciations'] = 'John Smith = Giôn'
        with self.assertRaisesRegex(ValueError, 'xác nhận'):
            self.engine.export(self.job)
        self.engine.confirm_manual_take(self.job, {'segment_id': '0'})
        self.engine.export(self.job)
        self.assertEqual(self.job['segments'][0]['audio_path'], take)

    def test_translation_edit_and_project_move_preserve_all_manual_takes(self):
        takes = [self.import_take(name) for name in ('first.wav', 'second.wav')]
        self.edit_translation('Bản dịch đã sửa.')
        with self.assertRaisesRegex(ValueError, 'xác nhận'):
            self.engine.export(self.job)
        original = self.engine.jobs.directory(self.job_id)
        stored = read_json(original / 'project.json')['segments'][0]
        self.assertEqual([Path(item['audio_path']).name for item in stored['manual_takes']],
                         [Path(take).name for take in takes])
        self.assertFalse(any(Path(item['audio_path']).is_absolute() for item in stored['manual_takes']))
        moved = self.fixture.root / 'moved'
        self.assertTrue(moved.resolve().is_relative_to(self.fixture.root.resolve()))
        original.rename(moved)
        opened = self.engine.jobs.open_project(moved)
        moved_takes = [Path(take['audio_path']) for take in opened['segments'][0]['manual_takes']]
        self.assertTrue(all(take.is_file() and take.is_relative_to(moved) for take in moved_takes))
        self.engine.confirm_manual_take(opened, {'segment_id': '0', 'audio_path': str(moved_takes[0])})
        self.assertEqual(opened['segments'][0]['audio_path'], str(moved_takes[0]))

    def test_matching_take_skips_only_automatic_normalizer(self):
        self.edit_translation('Bản dịch cần thu âm.')
        take = self.import_take('first.wav')
        real_preflight = providers.vieneu_text_preflight

        def drops_words(text):
            if text == 'Bản dịch cần thu âm.':
                return text, ['Bản dịch.'], [(8, 18)]
            return real_preflight(text)

        with patch.object(providers, 'vieneu_text_preflight', side_effect=drops_words):
            self.engine.export(self.job)
        self.assertEqual(self.job['segments'][0]['audio_path'], take)

    def test_project_summary_resolves_manual_take_in_its_project_directory(self):
        self.import_take('first.wav')
        listed = self.engine.jobs.list()[0]
        opened = self.engine.jobs.view(self.engine.jobs.load(self.job_id))
        self.assertEqual(listed['text_quality_summary'], opened['text_quality_summary'])
        self.assertEqual(listed['review_count'], opened['review_count'])

    def test_protected_rows_follow_unique_source_and_timing_when_asr_inserts_cue(self):
        self.edit_translation('Bản dịch đã sửa.')
        take = self.import_take('first.wav')
        old = self.job['segments'][0]
        response = [dict(id='0', text='New opening', start=.0, end=.01),
                    dict(id='1', text=old['text'], start=old['start'], end=old['end']),
                    dict(id='2', text='Line 1', start=.5, end=.9)]
        with patch.object(providers, 'transcribe', return_value=response):
            self.engine.stage_transcribe(self.job, force=True)
        self.assertNotIn('translation', self.job['segments'][0])
        self.assertEqual(self.job['segments'][1]['translation'], 'Bản dịch đã sửa.')
        self.assertEqual(self.job['segments'][1]['audio_path'], take)

    def test_unmatched_protected_row_rejects_asr_before_replacing_artifacts(self):
        self.edit_translation('Bản dịch đã sửa.')
        before = self.job['artifacts']['transcript']
        folder = Path(before).parent
        transcripts = set(folder.glob('transcript-*.json'))
        with patch.object(providers, 'transcribe', return_value=[dict(id='0', text='Line 0', start=.01, end=.4)]):
            with self.assertRaisesRegex(ValueError, '0'):
                self.engine.stage_transcribe(self.job, force=True)
        self.assertEqual(self.job['artifacts']['transcript'], before)
        self.assertEqual(set(folder.glob('transcript-*.json')), transcripts)
        self.assertEqual(self.job['segments'][0]['translation'], 'Bản dịch đã sửa.')
