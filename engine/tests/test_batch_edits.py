import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers
from dubbing.pipeline import Cancelled
import test_manual_save_latency


class BatchEditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_manual_save_latency.ManualSaveTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.job = self.fixture.job

    def save(self, edits):
        return self.engine.dispatch({'action': 'edit_segments', 'job_id': self.job['id'], 'edits': edits})

    def test_batch_saves_once_offline_and_retains_the_model_receipt(self):
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('Saving must remain offline')), \
                patch.object(self.engine, 'persist_translation', wraps=self.engine.persist_translation) as persist, \
                patch.object(self.engine.jobs, 'save', wraps=self.engine.jobs.save) as snapshot:
            saved = self.save([{'id': '0', 'text': '  Bản sửa thứ nhất.  '}, {'id': '1', 'text': 'Bản sửa thứ hai.'}])
        self.assertEqual([row['translation'] for row in saved['segments']], ['Bản sửa thứ nhất.', 'Bản sửa thứ hai.'])
        self.assertEqual(saved['translation_identity'], self.fixture.identity)
        self.assertTrue(all(row['translation_manual'] for row in saved['segments']))
        self.assertEqual(persist.call_count, 1)
        self.assertEqual(snapshot.call_count, 1)
        self.assertEqual(sum(event['type'] == 'project' for event in self.fixture.events), 1)
        persisted = self.engine.jobs.load(saved['id'])
        self.assertEqual(self.engine.jobs.view(persisted)['segments'], saved['segments'])
        self.assertEqual(saved['revision'], self.job['revision'] + 1)

    def test_invalid_selection_cannot_partially_edit_or_write_the_project(self):
        before = copy.deepcopy(self.job['segments'])
        invalid = (None, [], {}, [{'id': '0', 'text': 'Valid'}, {'id': 'missing', 'text': 'Invalid'}],
                   [{'id': '0', 'text': 'Valid'}, {'id': '0', 'text': 'Duplicate'}],
                   [{'id': '0', 'text': 'Valid'}, {'id': '1', 'text': ' '}],
                   [{'id': '0', 'text': 'Valid'}, {'id': '1', 'text': 'x' * 2001}],
                   [{'id': [], 'text': 'Invalid'}], [{'id': '0', 'text': 1}])
        for edits in invalid:
            with self.subTest(edits=edits), patch.object(self.engine.jobs, 'save', wraps=self.engine.jobs.save) as snapshot:
                with self.assertRaises(ValueError):
                    self.save(edits)
                self.assertEqual(snapshot.call_count, 0)
                self.assertEqual(self.engine.jobs.load(self.job['id'])['segments'], before)

    def test_batch_keeps_unchanged_manual_wav_and_invalidates_only_changed_text(self):
        for row in self.job['segments']:
            audio = self.engine.jobs.directory(self.job['id']) / '05-voice' / f"{row['id']}.wav"
            audio.write_bytes(b'fixture wav retained by identity')
            row.update(audio_path=str(audio), audio_key='old-key', audio_manual=True,
                       spoken_text='Previously spoken.', spoken_text_version=1,
                       translation_stale=True, translation_generation_issue='Incomplete JSON')
        self.engine.jobs.save(self.job)
        saved = self.save([{'id': '0', 'text': 'Xin chào.'}, {'id': '1', 'text': 'Nội dung mới.'}])
        unchanged, changed = saved['segments']
        self.assertEqual(unchanged['audio_path'], self.job['segments'][0]['audio_path'])
        self.assertEqual(Path(unchanged['audio_path']).read_bytes(), b'fixture wav retained by identity')
        self.assertTrue(unchanged['audio_manual'])
        self.assertEqual(unchanged['spoken_text'], 'Previously spoken.')
        self.assertIsNone(changed['audio_path'])
        self.assertFalse(changed['audio_manual'])
        self.assertNotIn('spoken_text', changed)
        self.assertTrue(all(not row.get('translation_generation_issue') for row in saved['segments']))
        self.assertEqual(saved['stages']['translate']['status'], 'ready')

    def test_configuration_change_does_not_bless_unselected_automatic_results(self):
        self.engine.settings['ollama_model'] = 'qwen2.5:7b'
        saved = self.save([{'id': '0', 'text': 'Tôi đã sửa.'}])
        self.assertFalse(saved['segments'][0]['translation_stale'])
        self.assertTrue(saved['segments'][1]['translation_stale'])
        self.assertEqual(saved['translation_identity'], self.fixture.identity)
        self.assertEqual(saved['stages']['translate']['status'], 'stale')

    def test_pause_boundary_durably_commits_the_whole_validated_batch(self):
        marker = self.fixture.root / 'pause-batch'
        marker.touch()
        self.engine.pause_path = marker
        saved = self.save([{'id': '0', 'text': 'Bản sửa một.'}, {'id': '1', 'text': 'Bản sửa hai.'}])
        self.assertEqual(saved['status'], 'paused')
        self.assertEqual([row['translation'] for row in self.engine.jobs.load(saved['id'])['segments']],
                         ['Bản sửa một.', 'Bản sửa hai.'])

    def test_cancel_after_artifact_write_retains_the_whole_batch_for_recovery(self):
        marker = self.fixture.root / 'cancel-batch'
        self.engine.cancel_path = marker
        persist = self.engine.persist_translation

        def cancel_after_persist(job):
            persist(job)
            marker.touch()

        with patch.object(self.engine, 'persist_translation', side_effect=cancel_after_persist):
            with self.assertRaises(Cancelled):
                self.save([{'id': '0', 'text': 'Bản sửa một.'}, {'id': '1', 'text': 'Bản sửa hai.'}])
        saved = self.engine.jobs.load(self.job['id'])
        self.assertEqual(saved['status'], 'cancelled')
        self.assertEqual([row['translation'] for row in saved['segments']], ['Bản sửa một.', 'Bản sửa hai.'])
        self.assertEqual(sum(event['type'] == 'project' for event in self.fixture.events), 1)


if __name__ == '__main__':
    unittest.main()
