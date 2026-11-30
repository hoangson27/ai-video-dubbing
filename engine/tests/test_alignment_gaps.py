import copy
import tempfile
import unittest
import wave
from pathlib import Path

from dubbing.alignment import RATE, align
from test_workflow import tone


class AlignmentGapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def segment(self, identity, start, end, length):
        path = self.root / f'{identity}.wav'
        tone(path, length)
        return {'id': identity, 'start': start, 'end': end, 'audio_path': str(path)}

    def render(self, segments, duration, **options):
        speeds = []

        def retime(source, destination, speed):
            speeds.append(speed)
            with wave.open(str(source)) as audio:
                tone(destination, audio.getnframes() / RATE / speed)

        output = self.root / 'aligned.wav'
        warnings = align(segments, duration, output, retime, lambda: None, **options)
        with wave.open(str(output)) as audio:
            samples = audio.readframes(audio.getnframes())
            self.assertEqual(audio.getnframes(), round(duration * RATE))
        return samples, speeds, warnings

    def test_available_gap_is_used_before_speed_and_cue_metadata_is_unchanged(self):
        segments = [self.segment('a', .1, .5, .7), self.segment('b', 1.1, 1.3, .1)]
        before = copy.deepcopy(segments)
        samples, speeds, warnings = self.render(segments, 1.5)
        self.assertEqual(speeds, [])
        self.assertNotEqual(samples[round(.6 * RATE) * 2:round(.7 * RATE) * 2], bytes(round(.1 * RATE) * 2))
        self.assertIn('khoảng nghỉ', warnings.get('a', ''))
        self.assertEqual(segments, before)

    def test_opt_in_uses_gentle_retime_before_borrowing_a_gap(self):
        segments = [self.segment('a', .1, 1.1, 1.24), self.segment('b', 1.5, 1.7, .1)]
        _, original_speeds, original_warnings = self.render(segments, 2)
        self.assertEqual(original_speeds, [])
        self.assertIn('0.240', original_warnings['a'])

        samples, speeds, warnings = self.render(segments, 2, fit_speech_to_cues=True)
        self.assertEqual(speeds, [1.24])
        self.assertEqual(samples[round(1.1 * RATE) * 2:round(1.5 * RATE) * 2], bytes(round(.4 * RATE) * 2))
        self.assertNotIn('a', warnings)

    def test_opt_in_reports_any_remaining_gap_after_reaching_the_speed_limit(self):
        segments = [self.segment('a', .1, 1.1, 1.8), self.segment('b', 1.5, 1.7, .1)]
        _, speeds, warnings = self.render(segments, 2, fit_speech_to_cues=True)
        self.assertEqual(speeds, [1.3])
        self.assertIn('khoảng nghỉ', warnings['a'])
        self.assertNotIn('đã được cắt', warnings['a'])

    def test_tail_extension_is_bounded_before_existing_speed_and_cut(self):
        samples, speeds, warnings = self.render([self.segment('a', .1, .3, 2)], 2)
        self.assertEqual(speeds, [1.3])
        self.assertIn('đã được cắt', warnings['a'])
        self.assertEqual(samples[round(1.05 * RATE) * 2:], bytes(round(.95 * RATE) * 2))

    def test_gap_never_crosses_next_start_or_video_end(self):
        segments = [self.segment('a', .1, .3, .9), self.segment('b', .5, .7, .9)]
        samples, speeds, warnings = self.render(segments, .8)
        self.assertEqual(speeds, [1.3, 1.3])
        self.assertIn('đã được cắt', warnings['a'])
        self.assertIn('đã được cắt', warnings['b'])
        # Separate fades leave a zero at each cue boundary, even for long speech.
        self.assertEqual(samples[round(.5 * RATE) * 2:round(.5 * RATE) * 2 + 2], b'\0\0')

    def test_overlapping_original_cues_do_not_receive_extra_time(self):
        segments = [self.segment('a', .1, .6, .9), self.segment('b', .4, .6, .1)]
        samples, speeds, warnings = self.render(segments, 1)
        self.assertEqual(speeds, [1.3])
        self.assertIn('Trùng thời gian', warnings['a'])
        self.assertNotIn('khoảng nghỉ', warnings['a'])
        self.assertEqual(samples[round(.6 * RATE) * 2:], bytes(round(.4 * RATE) * 2))


if __name__ == '__main__':
    unittest.main()
