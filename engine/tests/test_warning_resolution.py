"""Automatic repair is measured and bounded, including manual text."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from test_workflow import tone


class WarningResolutionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        created = self.fixture.create(new_project=True)
        # Establish independent source/translation/audio fixtures without the
        # automatic feature repairing the deliberately bad inputs in advance.
        job = self.engine.jobs.load(created['id'])
        job['options']['auto_resolve_warnings'] = False
        self.engine.jobs.save(job)
        done = self.engine.dispatch({'action': 'run', 'job_id': created['id']})
        self.job = self.engine.jobs.load(done['id'])
        self.identity = self.job['id']

    def save_problem(self):
        self.job['options'].update(auto_resolve_warnings=True, fit_speech_to_cues=True)
        self.job['segments'][0].update(translation='This is an English sentence.', translation_manual=False)
        self.engine.jobs.save(self.job)

    def test_auto_repair_applies_translation_without_creating_backup(self):
        self.save_problem()
        directory = self.engine.jobs.directory(self.identity)
        old_audio = Path(self.job['segments'][0]['audio_path'])
        old_audio_bytes = old_audio.read_bytes()
        done = self.engine.dispatch({'action': 'resolve_warnings', 'job_id': self.identity})
        self.assertEqual(done['segments'][0]['translation'], 'Việt 0')
        self.assertEqual(done['stages']['align']['status'], 'ready')
        self.assertEqual(done['warning_resolution']['summary']['blocked'], 0)
        self.assertGreater(done['warning_resolution']['summary']['fixed'], 0)
        self.assertEqual(old_audio.read_bytes(), old_audio_bytes)
        self.assertTrue(Path(done['segments'][0]['audio_path']).is_file())
        self.assertEqual(done['exports'], self.job['exports'])
        self.assertNotIn('warning_resolution_history', done)
        self.assertNotIn('snapshot_id', done['warning_resolution'])
        self.assertFalse(list((directory / 'logs').glob('warning-before-*.json')))

    def test_synthesis_retries_warnings_after_an_older_run_without_an_explicit_repair_request(self):
        self.save_problem()
        segment_id = self.job['segments'][0]['id']
        self.job['warning_resolution'] = {
            'version': 'warning-resolution-v1', 'state': 'paused',
            'attempts': {f'translation:{segment_id}': {'count': 1, 'reason': ''}},
        }
        self.engine.jobs.save(self.job)
        done = self.engine.dispatch({'action': 'run_stage', 'job_id': self.identity, 'stage': 'synthesize'})
        self.assertEqual(done['segments'][0]['translation'], 'Việt 0')
        self.assertEqual(done['stages']['synthesize']['status'], 'ready')
        self.assertFalse(list((Path(done['directory']) / 'logs').glob('warning-before-*.json')))

    def test_unresolved_source_warning_stays_visible_while_other_issues_are_repaired(self):
        self.save_problem()
        self.job['segments'][1]['asr_warning'] = 'Nhận dạng chưa chắc chắn; nghe lại lời gốc để kiểm tra.'
        self.engine.jobs.save(self.job)
        def no_evidence(engine, job, issues, *, attempt=None):
            return [dict(issue, status='unresolved', reason='Nhận dạng lại chưa đủ chắc chắn.') for issue in issues]
        with patch('dubbing.source_repair.repair_source_warnings', no_evidence):
            done = self.engine.dispatch({'action': 'resolve_warnings', 'job_id': self.identity})
        self.assertEqual(done['segments'][0]['translation'], 'Việt 0')
        self.assertTrue(done['segments'][1]['asr_warning'])
        remaining = done['warning_resolution']['items']
        self.assertTrue(any(item['code'] == 'source_asr' and item['status'] == 'unresolved'
                            and item['reason'] for item in remaining))
        self.assertEqual(done['warning_resolution']['state'], 'needs_review')

    def test_project_ignores_retired_undo_metadata(self):
        directory = self.engine.jobs.directory(self.identity)
        manifest = directory / 'project.json'
        saved = json.loads(manifest.read_bytes())
        saved['warning_resolution_history'] = [{'id': 'old-run', 'snapshot_path': '../old-backup.json'}]
        saved['warning_resolution'] = {'state': 'restored', 'snapshot_id': 'old-run'}
        manifest.write_text(json.dumps(saved), encoding='utf-8')
        opened = self.engine.dispatch({'action': 'get_job', 'job_id': self.identity})
        self.assertEqual(opened['segments'][0]['translation'], self.job['segments'][0]['translation'])
        self.assertNotIn('warning_resolution_history', opened)
        self.assertNotIn('snapshot_id', opened['warning_resolution'])
        self.assertEqual(json.loads(manifest.read_bytes()), saved)
        with self.assertRaisesRegex(ValueError, 'không hợp lệ'):
            self.engine.dispatch({'action': 'restore_warning_resolution', 'job_id': self.identity,
                                  'resolution_id': 'old-run'})
        self.engine.jobs.save(self.engine.jobs.load(self.identity))
        self.assertNotIn('warning_resolution_history', json.loads(manifest.read_bytes()))

    def test_missing_helper_leaves_overflow_and_blocks_publish_without_infinite_retries(self):
        self.job['options'].update(auto_resolve_warnings=True, fit_speech_to_cues=True)
        self.job['options']['source_language'] = 'vi'
        for row in self.job['segments']:
            row['translation'] = 'Một câu hoàn chỉnh.'
            row['text'] = 'Một câu hoàn chỉnh.'
            row['audio_key'] = self.engine.segment_audio_key(row, self.job['options'], self.engine.tts_key())
            tone(Path(row['audio_path']), 2.)
            self.engine.measure_segment_audio(row)
        self.engine.jobs.save(self.job)
        with patch.object(providers, 'ollama_models', return_value=[]) as models:
            done = self.engine.dispatch({'action': 'resolve_warnings', 'job_id': self.identity})
        self.assertEqual(done['status'], 'paused')
        self.assertGreater(done['warning_resolution']['summary']['blocked'], 0)
        self.assertLessEqual(models.call_count, 4)
        self.assertTrue(any(item['status'] == 'unresolved' and item['reason']
                            for item in done['warning_resolution']['items']))
        with self.assertRaises(ValueError):
            self.engine.stage_mux(self.engine.jobs.load(self.identity))

    def test_automatic_fit_measures_configured_hy_mt_candidate_before_replacing_voice(self):
        model = 'hy-mt3:1.8b-q8_0'
        self.job['options'].update(auto_resolve_warnings=True, fit_speech_to_cues=True, source_language='vi')
        row = self.job['segments'][0]
        text = 'Chúng ta sẽ bắt đầu vào buổi sáng.'
        row.update(text=text, translation=text)
        row['audio_key'] = self.engine.segment_audio_key(row, self.job['options'], self.engine.tts_key())
        tone(Path(row['audio_path']), 1.8)
        self.engine.measure_segment_audio(row)
        self.engine.jobs.save(self.job)
        requests = []

        def ollama(endpoint, payload=None, **kwargs):
            if endpoint == '/api/tags':
                return {'models': [{'model': model, 'digest': 'test', 'size': 100}]}
            requests.append(payload)
            return {'done': True, 'done_reason': 'stop', 'message': {'content': 'Ta bắt đầu buổi sáng.'}}

        with patch.object(providers, 'translation_identity', return_value={'model': model}), \
             patch.object(providers, 'ollama_request', side_effect=ollama):
            done = self.engine.dispatch({'action': 'resolve_warnings', 'job_id': self.identity})
        self.assertEqual(done['stages']['align']['status'], 'ready')
        fitted = done['segments'][0]
        self.assertEqual(requests[0]['model'], model)
        self.assertNotIn('format', requests[0])
        self.assertIn('For timed dubbing', requests[0]['messages'][0]['content'])
        self.assertEqual(fitted['translation'], text)
        self.assertEqual(fitted['spoken_text'], 'Ta bắt đầu buổi sáng.')
        self.assertLess(fitted['audio_measurement']['frames'], row['audio_measurement']['frames'])

    def test_open_and_list_do_not_schedule_repairs_or_rewrite_history(self):
        self.save_problem()
        manifest = self.engine.jobs.directory(self.identity) / 'project.json'
        before = manifest.read_bytes()
        with patch.object(providers, 'ollama_request', side_effect=AssertionError('read ran model')):
            self.engine.dispatch({'action': 'get_job', 'job_id': self.identity})
            self.engine.dispatch({'action': 'list_jobs'})
        self.assertEqual(manifest.read_bytes(), before)
        self.assertNotIn('warning_resolution_history', json.loads(before))


if __name__ == '__main__':
    unittest.main()
