import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers
from dubbing.pipeline import Engine


class ManualSaveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / 'video.mp4'
        source.write_bytes(b'fixture video')
        self.events = []
        self.engine = Engine(self.root, {}, None, self.events.append)
        project = self.engine.dispatch({'action': 'create_project', 'source': str(source), 'options': {}})
        self.job = self.engine.jobs.load(project['id'])
        self.identity = {'provider': 'ollama', 'model': providers.OLLAMA_DEFAULT_MODEL, 'digest': 'old-weights',
                         'prompt_version': providers.translation_prompt_version(self.engine.settings), 'details': {}}
        self.job.update(metadata={'duration': 2}, translation_identity=self.identity,
                        segments=[{'id': str(i), 'start': i, 'end': i + .5, 'text': 'Source',
                                   'translation': 'Xin chào.'} for i in range(2)])
        self.job['translation_key'] = self.engine.translation_signature(self.job, self.identity)
        self.job['stages']['translate'].update(status='ready', key=self.job['translation_key'])
        self.engine.jobs.save(self.job)
        self.events.clear()

    def save(self):
        return self.engine.dispatch({'action': 'edit_segment', 'job_id': self.job['id'],
                                     'segment_id': '0', 'text': 'Tôi đã sửa.'})

    def test_manual_save_does_not_wait_for_ollama_and_retains_unchanged_receipt(self):
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('Manual saving must not contact Ollama')):
            saved = self.save()
        self.assertEqual(saved['segments'][0]['translation'], 'Tôi đã sửa.')
        self.assertEqual(saved['translation_identity'], self.identity)
        self.assertEqual(saved['translation_key'], self.job['translation_key'])
        self.assertFalse(saved['segments'][1].get('translation_stale'))
        self.assertEqual(self.engine.jobs.load(self.job['id'])['segments'][0]['translation'], 'Tôi đã sửa.')

    def test_manual_save_publishes_only_one_final_durable_project_update(self):
        with patch.object(providers, 'ollama_models', return_value=[{'name': providers.OLLAMA_DEFAULT_MODEL,
                                                                  'digest': 'old-weights', 'size': 1}]):
            saved = self.save()
        updates = [event['data'] for event in self.events if event['type'] == 'project']
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]['status'], 'edited')
        self.assertEqual(updates[0]['revision'], saved['revision'])

    def test_changed_configuration_still_marks_other_automatic_translations_stale(self):
        for settings in ({'ollama_model': 'qwen2.5:7b'}, {'translation_repeat_penalty': 1.1}):
            with self.subTest(settings=settings):
                self.engine.jobs.save(self.job)
                self.engine.settings = settings
                with patch.object(providers, 'ollama_request', side_effect=AssertionError('Manual saving must stay offline')):
                    saved = self.save()
                self.assertTrue(saved['segments'][0]['translation_manual'])
                self.assertFalse(saved['segments'][0]['translation_stale'])
                self.assertTrue(saved['segments'][1]['translation_stale'])
                self.assertEqual(saved['translation_identity'], self.identity)

    def test_processing_rechecks_weights_after_offline_manual_save(self):
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('Manual saving must stay offline')):
            self.save()
        saved = self.engine.jobs.load(self.job['id'])
        changed = dict(self.identity, digest='new-weights')
        with patch.object(providers, 'translation_identity', return_value=changed) as lookup:
            self.engine.reconcile_translation(saved)
        lookup.assert_called_once()
        self.assertFalse(saved['segments'][0]['translation_stale'])
        self.assertTrue(saved['segments'][1]['translation_stale'])

    def test_pause_boundary_still_durably_saves_the_manual_edit(self):
        marker = self.root / 'pause'
        marker.touch()
        self.engine.pause_path = marker
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('Manual saving must stay offline')):
            saved = self.save()
        self.assertEqual(saved['status'], 'paused')
        self.assertEqual(self.engine.jobs.load(self.job['id'])['segments'][0]['translation'], 'Tôi đã sửa.')


if __name__ == '__main__':
    unittest.main()
