import copy
import importlib
import unittest
from unittest.mock import patch


class SpeechTimingTests(unittest.TestCase):
    def module(self):
        try:
            module = importlib.import_module('dubbing.speech_timing')
        except ModuleNotFoundError:
            self.fail('The shared speech timing planner is missing')
        return module

    @staticmethod
    def measurement(seconds, key='audio'):
        return {'frames': round(seconds * 48000), 'rate': 48000, 'audio_key': key, 'fingerprint': 'pcm-identity'}

    def test_gap_and_speed_are_information_and_never_block(self):
        timing = self.module()
        segments = [{'id': 'a', 'start': .1, 'end': .3, 'audio_key': 'audio'}]
        report = timing.build_plan(segments, 2, {'a': self.measurement(1.2)})
        self.assertEqual(report['summary'], dict(total=1, measured=1, ready=1, adjusted=1, blocked=0, review=0, pending=0))
        self.assertEqual({finding['code'] for finding in report['findings']}, {'timing_gap_used', 'timing_speed_adjusted'})
        self.assertTrue(all(finding['severity'] == 'info' and finding['blocks'] == [] for finding in report['findings']))
        self.assertAlmostEqual(report['slots'][0]['speed'], 1.2 / .95)
        metrics = report['quality']['a']['metrics']
        self.assertEqual(metrics['audio_seconds'], 1.2)
        self.assertEqual(metrics['available_seconds'], .95)
        self.assertEqual(metrics['shortage_seconds'], 0)

    def test_source_overlap_is_reviewable_when_actual_audio_fits(self):
        timing = self.module()
        segments = [{'id': 'a', 'start': .1, 'end': .7}, {'id': 'b', 'start': .5, 'end': .8}]
        report = timing.build_plan(segments, 1, {'a': self.measurement(.2, None), 'b': self.measurement(.1, None)})
        self.assertEqual(report['summary']['blocked'], 0)
        self.assertEqual(report['summary']['review'], 1)
        self.assertEqual([finding['code'] for finding in report['findings']], ['source_overlap'])

    def test_automatic_plan_can_borrow_real_gap_before_a_cue(self):
        timing = self.module()
        settings = {'fit_speech_to_cues': True, 'auto_resolve_warnings': True}
        measured = {'a': self.measurement(.75), 'b': self.measurement(.1)}
        for start in (.6, .8):
            with self.subTest(start=start):
                segments = [{'id': 'a', 'start': start, 'end': 1.0, 'audio_key': 'audio'},
                            {'id': 'b', 'start': 1.0, 'end': 1.4, 'audio_key': 'audio', 'audio_manual': True}]
                baseline = timing.build_plan(segments, 2, measured)
                planned = timing.build_plan(segments, 2, measured, options=settings)
                first, next_slot = planned['slots']
                self.assertEqual(baseline['summary']['blocked'], 1)
                self.assertEqual(planned['summary']['blocked'], 0)
                distance = start - first['start_frame'] / timing.RATE
                self.assertGreater(distance, 0)
                self.assertEqual(distance > timing.MAX_START_SHIFT, start == .8)
                self.assertEqual(next_slot['start_frame'], timing.RATE)
                self.assertLessEqual(first['start_frame'] + first['predicted_frames'], next_slot['start_frame'])
                self.assertEqual(segments[0]['start'], start)

    def test_ties_containment_and_end_bounds_retain_all_ids(self):
        timing = self.module()
        segments = [{'id': 'outer', 'start': .1, 'end': .9}, {'id': 'inner', 'start': .1, 'end': .2},
                    {'id': 'late', 'start': 1, 'end': 1.1}]
        report = timing.build_plan(segments, 1, {row['id']: self.measurement(.1, None) for row in segments})
        self.assertEqual([slot['id'] for slot in report['slots']], ['inner', 'outer', 'late'])
        self.assertEqual(set(report['quality']), {'outer', 'inner', 'late'})
        self.assertEqual(report['summary']['blocked'], 2)
        self.assertEqual({finding['code'] for finding in report['quality']['inner']['findings']}, {'source_overlap', 'timing_no_slot'})

    def test_group_findings_expand_to_every_member_once(self):
        timing = self.module()
        row = {'id': 'group', 'segment_ids': ['a', 'b'], 'start': 0, 'end': .2}
        report = timing.build_plan([row], .3, {'group': self.measurement(1, None)})
        self.assertEqual(report['summary']['total'], 2)
        self.assertEqual(report['summary']['blocked'], 2)
        self.assertEqual(set(report['quality']), {'a', 'b'})
        self.assertTrue(all(finding['segment_ids'] == ['a', 'b'] for finding in report['findings']))

    def test_projection_rejects_neighbor_change_without_audio_io(self):
        timing = self.module()
        segments = [{'id': 'a', 'start': 0, 'end': .4, 'audio_key': 'audio', 'translation': 'Xin chào'},
                    {'id': 'b', 'start': .7, 'end': .9, 'audio_key': 'audio', 'translation': 'Tạm biệt'}]
        for row in segments:
            row['audio_measurement'] = self.measurement(.2)
        report = timing.build_plan(segments, 1, {row['id']: row['audio_measurement'] for row in segments})
        for row in segments:
            row['timing_quality'] = report['quality'][row['id']]
        job = {'metadata': {'duration': 1}, 'options': {}, 'segments': segments}
        self.assertEqual(timing.assess_project_timing(job)['summary']['ready'], 2)
        before = copy.deepcopy(job)
        segments[1]['start'] = .6
        with patch('builtins.open', side_effect=AssertionError('Projection must not read files')):
            projected = timing.assess_project_timing(job)
        self.assertEqual(projected['summary']['pending'], 2)
        self.assertEqual(projected['quality']['a']['status'], 'stale')
        self.assertEqual(projected['summary']['blocked'], 0)
        self.assertEqual(before['segments'][0], segments[0])

    def test_missing_measurement_keeps_text_estimate_informational(self):
        timing = self.module()
        report = timing.assess_project_timing({'metadata': {'duration': 1}, 'options': {}, 'segments': [
            {'id': 'a', 'start': 0, 'end': .1, 'translation': 'rất nhiều âm tiết trong một khung cực ngắn'}]})
        self.assertEqual(report['summary']['pending'], 1)
        self.assertEqual(report['summary']['blocked'], 0)
        self.assertEqual(report['summary']['review'], 0)
        self.assertEqual(report['findings'][0]['phase'], 'estimate')
        self.assertEqual(report['findings'][0]['severity'], 'info')

    def test_projection_before_probe_with_null_metadata_stays_pending(self):
        timing = self.module()
        report = timing.assess_project_timing({'metadata': None, 'options': {}, 'segments': [
            {'id': 'a', 'start': 0, 'end': .5, 'translation': 'Xin chào'}]})
        self.assertEqual(report['summary']['pending'], 1)


if __name__ == '__main__':
    unittest.main()
