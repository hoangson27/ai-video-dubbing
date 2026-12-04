import copy
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from dubbing.alignment import RATE, AlignmentNeedsReview, align
from dubbing.speech_timing import measure_audio
from dubbing.media import Media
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

    def test_overflow_preserves_previous_destination_and_reports_every_cue(self):
        segments = [self.segment('a', .1, .3, .9), self.segment('b', .5, .7, .9)]
        output = self.root / 'previous.wav'
        output.write_bytes(b'previous verified artifact')
        with self.assertRaises(AlignmentNeedsReview) as raised:
            align(segments, .8, output, lambda *_: None, lambda: None)
        self.assertEqual(output.read_bytes(), b'previous verified artifact')
        self.assertEqual(raised.exception.report['summary']['blocked'], 2)
        self.assertEqual({item for finding in raised.exception.report['findings']
                          if finding['severity'] == 'error' for item in finding['segment_ids']}, {'a', 'b'})

    def test_opt_in_uses_available_gap_before_retiming(self):
        segments = [self.segment('a', .1, 1.1, 1.24), self.segment('b', 1.5, 1.7, .1)]
        _, original_speeds, original_warnings = self.render(segments, 2)
        self.assertEqual(original_speeds, [])
        self.assertIn('0.240', original_warnings['a'])

        samples, speeds, warnings = self.render(segments, 2, fit_speech_to_cues=True)
        self.assertEqual(speeds, [])
        self.assertNotEqual(samples[round(1.1 * RATE) * 2:round(1.2 * RATE) * 2], bytes(round(.1 * RATE) * 2))
        self.assertIn('khoảng nghỉ', warnings['a'])
        self.assertEqual(warnings.report['summary']['blocked'], 0)

    def test_opt_in_uses_smallest_speed_needed_after_available_gap(self):
        segments = [self.segment('a', .1, 1.1, 1.8), self.segment('b', 1.5, 1.7, .1)]
        _, speeds, warnings = self.render(segments, 2, fit_speech_to_cues=True)
        self.assertAlmostEqual(speeds[0], 1.8 / 1.4)
        self.assertIn('khoảng nghỉ', warnings['a'])
        self.assertNotIn('đã được cắt', warnings['a'])

    def test_tail_extension_is_bounded_and_overflow_requires_review(self):
        with self.assertRaises(AlignmentNeedsReview) as raised:
            self.render([self.segment('a', .1, .3, 2)], 2)
        receipt = raised.exception.report['quality']['a']
        self.assertEqual(receipt['metrics']['capacity_frames'], 45600)
        self.assertIn('timing_overflow', [finding['code'] for finding in receipt['findings']])

    def test_gap_never_crosses_next_start_or_video_end(self):
        segments = [self.segment('a', .1, .3, .9), self.segment('b', .5, .7, .9)]
        with self.assertRaises(AlignmentNeedsReview) as raised:
            self.render(segments, .8)
        self.assertEqual(raised.exception.report['summary']['blocked'], 2)
        self.assertTrue(all(any(finding['code'] == 'timing_collision' for finding in receipt['findings'])
                            for receipt in raised.exception.report['quality'].values()))

    def test_overlapping_original_cues_do_not_receive_extra_time(self):
        segments = [self.segment('a', .1, .6, .9), self.segment('b', .4, .6, .1)]
        with self.assertRaises(AlignmentNeedsReview) as raised:
            self.render(segments, 1)
        receipt = raised.exception.report['quality']['a']
        self.assertEqual(receipt['metrics']['capacity_frames'], 14400)
        self.assertIn('source_overlap', [finding['code'] for finding in receipt['findings']])
        self.assertEqual(receipt['metrics']['used_gap_frames'], 0)

    def test_one_frame_overflow_after_real_retime_never_truncates(self):
        segments = [self.segment('a', 0, .25, 1.3), self.segment('b', 1, 1.25, 1.3)]
        destination = self.root / 'verified.wav'
        destination.write_bytes(b'previous artifact')

        def rounded_retime(source, output, speed):
            with wave.open(str(output), 'wb') as wav:
                wav.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                wav.writeframes(b'\x01\0' * 48001)

        with self.assertRaises(AlignmentNeedsReview) as raised:
            align(segments, 2, destination, rounded_retime, lambda: None)
        self.assertEqual(destination.read_bytes(), b'previous artifact')
        self.assertEqual(raised.exception.report['summary']['blocked'], 2)
        for receipt in raised.exception.report['quality'].values():
            self.assertEqual(receipt['metrics']['rendered_frames'], 48001)
            self.assertTrue(any(finding['code'] == 'timing_overflow' and finding['phase'] == 'aligned'
                                for finding in receipt['findings']))

    def test_success_receipt_records_all_original_and_rendered_frames(self):
        segment = self.segment('a', .1, .3, .7)
        _, _, result = self.render([segment], 1)
        slot = result.report['slots'][0]
        self.assertEqual(slot['measurement']['frames'], 33600)
        self.assertEqual(slot['rendered_frames'], 33600)
        self.assertEqual(result.report['output_measurement']['frames'], 48000)
        self.assertEqual(result.report['output_measurement']['fingerprint'], measure_audio(self.root / 'aligned.wav')['fingerprint'])

    def test_measurement_cache_reuses_pcm_scan_and_rechecks_changed_files(self):
        segment = self.segment('cache', 0, .3, .2)
        path = Path(segment['audio_path'])
        with patch('dubbing.speech_timing.wave.open', wraps=wave.open) as open_wav:
            measured = measure_audio(path, 'first')
            measured['frames'] = 1
            again = measure_audio(path, 'second')
            self.assertEqual(again['frames'], 9600)
            self.assertEqual(again['audio_key'], 'second')
            self.assertEqual(open_wav.call_count, 1)
            previous = again['fingerprint']
        tone(path, .3)
        with patch('dubbing.speech_timing.wave.open', wraps=wave.open) as open_wav:
            changed = measure_audio(path, 'third')
            self.assertEqual(changed['frames'], 14400)
            self.assertNotEqual(previous, changed['fingerprint'])
            self.assertEqual(open_wav.call_count, 1)

    def test_bounded_rounding_retry_updates_measured_speed_gap_and_shortage(self):
        segment = self.segment('a', 0, .25, 1.2)
        destination = self.root / 'rounded.wav'
        speeds = []

        def rounded_retime(source, output, speed):
            speeds.append(speed)
            frames = 48001 if len(speeds) == 1 else 47500
            with wave.open(str(output), 'wb') as wav:
                wav.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                wav.writeframes(b'\x01\0' * frames)

        result = align([segment], 1.2, destination, rounded_retime, lambda: None)
        receipt = result.report['quality']['a']
        self.assertEqual(len(speeds), 2)
        self.assertGreater(speeds[-1], 1.2)
        self.assertLessEqual(speeds[-1], 1.3)
        self.assertEqual(receipt['metrics']['rendered_frames'], 47500)
        self.assertEqual(receipt['metrics']['shortage_seconds'], 0)
        self.assertEqual(receipt['metrics']['speed'], speeds[-1])
        for finding in receipt['findings']:
            self.assertEqual(finding['metrics']['speed'], speeds[-1])
            self.assertEqual(finding['metrics']['used_gap_seconds'], 35500 / RATE)

    def test_changed_or_truncated_pcm_invalidates_saved_measurement(self):
        segment = self.segment('a', .1, .3, .2)
        segment['audio_measurement'] = measure_audio(segment['audio_path'])
        path = Path(segment['audio_path'])
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        with self.assertRaises(AlignmentNeedsReview) as raised:
            self.render([segment], 1)
        self.assertIn('audio_stale', [finding['code'] for finding in raised.exception.report['findings']])
        path.write_bytes(data[:-2])
        with self.assertRaises(AlignmentNeedsReview) as raised:
            self.render([segment], 1)
        self.assertIn('audio_invalid', [finding['code'] for finding in raised.exception.report['findings']])

    def test_measurement_rejects_odd_pcm_length_and_invalid_format_metadata(self):
        segment = self.segment('a', 0, .2, .1)
        path = Path(segment['audio_path'])
        original = bytearray(path.read_bytes())
        for start, end, value in ((40, 44, struct.pack('<I', 4799)),
                                  (28, 32, struct.pack('<I', 1)),
                                  (34, 36, struct.pack('<H', 15))):
            with self.subTest(field=start):
                data = bytearray(original)
                data[start:end] = value
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    measure_audio(path)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg absent')
    def test_real_ffmpeg_retime_measures_full_result_within_bounded_slot(self):
        segment = self.segment('a', 0, .25, 1.2)
        source_before = Path(segment['audio_path']).read_bytes()
        destination = self.root / 'ffmpeg-aligned.wav'
        result = align([segment], 1.3, destination, Media({'ffmpeg_path': shutil.which('ffmpeg')}).retime, lambda: None)
        slot = result.report['slots'][0]
        self.assertLessEqual(slot['rendered_frames'], 48000)
        self.assertGreater(slot['rendered_frames'], 40000)
        self.assertLessEqual(slot['speed'], 1.3)
        self.assertEqual(Path(segment['audio_path']).read_bytes(), source_before)
        self.assertEqual(measure_audio(destination)['frames'], 62400)


if __name__ == '__main__':
    unittest.main()
