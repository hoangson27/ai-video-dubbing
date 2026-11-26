import unittest
from pathlib import Path

import test_projects


class TranslationReviewEditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        self.job = self.engine.jobs.load(project['id'])
        self.row = self.job['segments'][0]
        self.row.update(audio_manual=True, translation_stale=True, translation_needs_review=True,
                        translation_generation_issue='Incomplete JSON', translation_error='Incomplete JSON')
        self.engine.jobs.save(self.job)

    def edit(self, text):
        return self.engine.dispatch({'action': 'edit_segment', 'job_id': self.job['id'],
                                     'segment_id': self.row['id'], 'text': text})

    def test_confirming_same_translation_keeps_selected_wav_and_clears_generation_review(self):
        audio = Path(self.row['audio_path'])
        before = audio.read_bytes()
        changed = self.edit(self.row['translation'])
        row = changed['segments'][0]
        self.assertEqual(row['audio_path'], str(audio))
        self.assertEqual(audio.read_bytes(), before)
        self.assertTrue(row['audio_manual'])
        self.assertEqual(row['audio_key'], self.row['audio_key'])
        self.assertEqual(row.get('spoken_text'), self.row.get('spoken_text'))
        self.assertFalse(row['translation_stale'])
        self.assertFalse(row['translation_needs_review'])
        self.assertFalse(row.get('translation_generation_issue'))
        calls = self.fixture.calls['tts']
        self.engine.dispatch({'action': 'run', 'job_id': self.job['id'], 'stop_after': 'synthesize'})
        self.assertEqual(self.fixture.calls['tts'], calls)

    def test_changing_translation_still_invalidates_previous_audio(self):
        row = self.edit('Nội dung mới cần đọc.')['segments'][0]
        self.assertFalse(row.get('audio_path'))
        self.assertFalse(row.get('audio_manual'))
        self.assertFalse(row.get('audio_key'))
        self.assertNotIn('spoken_text', row)

    def test_confirmation_does_not_silence_actual_language_warning(self):
        self.row['translation'] = 'Where are you going?'
        self.engine.jobs.save(self.job)
        row = self.edit(self.row['translation'])['segments'][0]
        self.assertFalse(row['translation_stale'])
        self.assertTrue(row['translation_needs_review'])
        self.assertTrue(row['translation_error'])
        self.assertFalse(row.get('translation_generation_issue'))


if __name__ == '__main__':
    unittest.main()
