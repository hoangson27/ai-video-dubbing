import copy
import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from test_workflow import tone


class TimingIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.project = self.fixture.create(new_project=True)

    def complete(self):
        self.engine.dispatch({'action': 'run', 'job_id': self.project['id']})
        return self.engine.jobs.load(self.project['id'])

    def test_overflow_pauses_with_all_findings_and_preserves_previous_artifacts(self):
        self.engine.dispatch({'action': 'update_project', 'job_id': self.project['id'], 'options': {'fit_speech_to_cues': False}})
        before = self.complete()
        previous = Path(before['artifacts']['dubbed'])
        checksum = hashlib.sha256(previous.read_bytes()).hexdigest()
        exported = Path(before['output'])
        for row in before['segments']:
            tone(Path(row['audio_path']), 2.)
            self.engine.measure_segment_audio(row)  # A trusted completed synthesis, not external corruption.
        self.engine.jobs.save(before)
        result = self.engine.dispatch({'action': 'run_stage', 'job_id': before['id'], 'stage': 'align', 'force': True})
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(result['stages']['align']['status'], 'paused')
        self.assertEqual(result['stages']['align']['reason'], 'timing_review_required')
        self.assertIsNone(result.get('error'))
        self.assertEqual(result['timing_quality_summary']['blocked'], 2)
        self.assertTrue(all(any(issue['code'] == 'timing_overflow' for issue in row['timing_quality']['findings'])
                            for row in result['segments']))
        self.assertEqual(hashlib.sha256(previous.read_bytes()).hexdigest(), checksum)
        self.assertTrue(exported.is_file())
        self.assertEqual(self.fixture.calls['tts'], 2)

    def test_tts_measurements_and_listing_share_counts_without_audio_or_model_work(self):
        job = self.complete()
        self.assertTrue(all(row.get('audio_measurement', {}).get('frames', 0) > 0 for row in job['segments']))
        manifest = self.engine.jobs.directory(job['id']) / 'project.json'
        before = manifest.read_bytes()
        with patch('wave.open', side_effect=AssertionError('listing scanned audio')), \
             patch.object(providers, 'ollama_request', side_effect=AssertionError('listing called model')):
            opened = self.engine.dispatch({'action': 'get_job', 'job_id': job['id']})
            listed = self.engine.jobs.list()[0]
        self.assertEqual(opened['timing_quality_summary'], listed['timing_quality_summary'])
        self.assertEqual(opened['review_count'], listed['review_count'])
        self.assertEqual(manifest.read_bytes(), before)

    def test_export_does_not_bless_a_changed_source_wav_as_current_speech(self):
        job = self.complete()
        before = copy.deepcopy(job['segments'][0]['audio_measurement'])
        count = len(job['exports'])
        tone(Path(job['segments'][0]['audio_path']), .05)
        result = self.engine.dispatch({'action': 'export', 'job_id': job['id']})
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(len(result['exports']), count)
        self.assertEqual(result['segments'][0]['audio_measurement'], before)
        self.assertTrue(any(issue['code'] == 'audio_stale' for issue in result['segments'][0]['timing_quality']['findings']))

    def test_synthesis_rebuilds_corrupt_unchanged_audio_instead_of_blessing_it(self):
        job = self.complete()
        old = copy.deepcopy(job['segments'][0])
        tone(Path(old['audio_path']), .05)
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '1', 'text': 'Xin chào các bạn.'})
        done = self.engine.dispatch({'action': 'export', 'job_id': job['id']})
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['segments'][0]['audio_measurement']['fingerprint'], old['audio_measurement']['fingerprint'])
        self.assertNotEqual(done['segments'][0]['audio_path'], old['audio_path'])
        self.assertEqual(self.fixture.calls['tts'], 4)

    def test_new_speech_retires_previous_audio_corruption_findings(self):
        job = self.complete()
        tone(Path(job['segments'][0]['audio_path']), .05)
        self.engine.dispatch({'action': 'export', 'job_id': job['id']})
        updated = self.engine.dispatch({'action': 'apply_spoken_text', 'job_id': job['id'], 'segment_id': '0',
                                       'text': 'Việt 0 nhé.'})
        self.assertFalse(updated['segments'][0].get('audio_measurement_error'))
        self.assertIn(updated['segments'][0]['timing_quality']['status'], ('pending', 'stale'))

    def test_corrupt_shared_cache_is_regenerated_when_current_audio_is_missing(self):
        job = self.complete()
        row = job['segments'][0]
        original = copy.deepcopy(row['audio_measurement'])
        cached = self.engine.speech_cache / f"tts-{row['audio_key']}.wav"
        tone(cached, .05)
        Path(row['audio_path']).unlink()
        done = self.engine.dispatch({'action': 'export', 'job_id': job['id']})
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(done['segments'][0]['audio_measurement']['fingerprint'], original['fingerprint'])
        self.assertEqual(self.fixture.calls['tts'], 3)

    def test_direct_mux_rejects_legacy_alignment_without_verified_receipt(self):
        job = self.complete()
        history = copy.deepcopy(job['exports'])
        job.pop('alignment_receipt', None)
        for row in job['segments']:
            row.pop('timing_quality', None)
        with patch.object(self.engine, 'publish', side_effect=AssertionError('legacy audio was published')):
            with self.assertRaisesRegex(ValueError, 'đồng bộ|thời gian|kiểm tra'):
                self.engine.stage_mux(job)
        self.assertEqual(job['exports'], history)

    def test_neighbor_edit_invalidates_old_timing_without_rewriting_unrelated_speech(self):
        job = self.complete()
        first_audio = job['segments'][0]['audio_path']
        self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'], 'segment_id': '1',
                              'text': job['segments'][1]['text'], 'start': .2, 'end': .9})
        current = self.engine.dispatch({'action': 'get_job', 'job_id': job['id']})
        self.assertIn(current['segments'][0]['timing_quality']['status'], ('stale', 'pending', 'blocked'))
        self.assertEqual(current['segments'][0]['audio_path'], first_audio)
        self.assertEqual(self.fixture.calls['tts'], 2)

    def test_direct_publish_cannot_substitute_unverified_audio_for_verified_mix(self):
        job = self.complete()
        replacement = self.fixture.root / 'unverified.wav'
        tone(replacement, 2.)
        with patch.object(self.engine.media, 'mux', side_effect=AssertionError('unverified mix was used')):
            with self.assertRaisesRegex(ValueError, 'đồng bộ|thời gian|xác minh'):
                self.engine.publish(job, Path(job['source']), job['metadata'], replacement, False)

    def test_spoken_edit_keeps_quantities_written_as_vietnamese_words(self):
        from dubbing.speech_edits import validate_spoken_edit
        row = {'id': '1', 'start': 0, 'end': 3, 'text': 'Wait ten seconds.',
               'translation': 'Đợi mười giây rồi tắt bếp.'}
        options = {'source_language': 'en', 'target_language': 'vi', 'voice': '', 'speed': 1}
        with patch.object(providers, 'vieneu_text_preflight', side_effect=lambda text: (text, [text], [])):
            with self.assertRaisesRegex(ValueError, 'số|đơn vị'):
                validate_spoken_edit(row, options, 'Đợi hai giây rồi tắt bếp.')
            self.assertEqual(validate_spoken_edit(row, options, 'Đợi mười giây, tắt bếp.'), 'Đợi mười giây, tắt bếp.')

    def test_model_approval_receipt_path_does_not_change_listed_timing_identity(self):
        from dubbing.jobs import write_json
        job = self.complete()
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0',
                              'text': 'Xin chào các bạn thân mến.'})
        self.engine.dispatch({'action': 'apply_spoken_text', 'job_id': job['id'], 'segment_id': '0',
                              'text': 'Xin chào bạn.'})
        current = self.engine.jobs.load(job['id'])
        receipt = self.engine.jobs.directory(job['id']) / '04-translation/speech-edit-fixture.json'
        write_json(receipt, {'response': {'text': 'Xin chào bạn.'}})
        current['segments'][0]['speech_override']['receipt'] = str(receipt)
        self.engine.jobs.save(current)
        self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'synthesize'})
        opened = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'align'})
        listed = self.engine.jobs.list()[0]
        self.assertEqual(opened['timing_quality_summary']['ready'], 2)
        self.assertEqual(listed['timing_quality_summary'], opened['timing_quality_summary'])

    def test_spoken_edit_preserves_caption_and_rebuilds_only_affected_voice(self):
        job = self.complete()
        self.engine.dispatch({'action': 'edit_segment', 'job_id': job['id'], 'segment_id': '0',
                              'text': 'Xin chào các bạn thân mến.'})
        self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'synthesize'})
        before = self.engine.jobs.load(job['id'])
        old_audio = before['segments'][0]['audio_path']
        good_audio = before['segments'][1]['audio_path']
        calls = self.fixture.calls['tts']
        result = self.engine.dispatch({'action': 'apply_spoken_text', 'job_id': job['id'], 'segment_id': '0',
                                       'text': 'Xin chào bạn.'})
        self.assertEqual(result['segments'][0]['translation'], 'Xin chào các bạn thân mến.')
        self.assertEqual(self.fixture.calls['tts'], calls)
        self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'synthesize'})
        saved = self.engine.jobs.load(job['id'])
        self.assertEqual(saved['segments'][0]['spoken_text'], 'Xin chào bạn.')
        self.assertEqual(saved['segments'][1]['audio_path'], good_audio)
        self.assertNotEqual(saved['segments'][0]['audio_path'], old_audio)
        self.assertTrue(Path(old_audio).is_file())
        self.assertEqual(self.fixture.calls['tts'], calls + 1)

    def test_new_project_groups_fragments_by_default_and_reuses_audio_without_caption_changes(self):
        job = self.complete()
        for row in job['segments']:
            tone(Path(row['audio_path']), 1.)
            self.engine.measure_segment_audio(row)
        self.engine.jobs.save(job)
        original = [(row['id'], row['text'], row['translation'], row['start'], row['end']) for row in job['segments']]
        calls = self.fixture.calls['tts']
        done = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'align', 'force': True})
        self.assertEqual(done['stages']['align']['status'], 'ready')
        self.assertTrue(any(group['segment_ids'] == ['0', '1'] for group in done.get('speech_groups', [])))
        self.assertEqual(done['timing_quality_summary']['pending'], 0)
        self.assertEqual(done['timing_quality_summary']['ready'], 2)
        self.assertEqual([(row['id'], row['text'], row['translation'], row['start'], row['end']) for row in done['segments']], original)
        self.assertEqual(self.fixture.calls['tts'], calls + 1)
        self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'align', 'force': True})
        self.assertEqual(self.fixture.calls['tts'], calls + 1)
        current = self.engine.jobs.load(job['id'])
        old_group = next(group for group in current['speech_groups'] if group['selected'])
        tone(Path(old_group['audio_path']), .05)
        regenerated = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'align', 'force': True})
        new_group = next(group for group in regenerated['speech_groups'] if group['selected'])
        self.assertEqual(self.fixture.calls['tts'], calls + 2)
        self.assertNotEqual(new_group['audio_path'], old_group['audio_path'])


if __name__ == '__main__':
    unittest.main()
