import hashlib
import io
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from dubbing.alignment import BLOCK, RATE, align, write_normalized
from dubbing.media import Media


def write_wav(path, samples, *, channels=1, width=2, rate=RATE):
    with wave.open(str(path), 'wb') as output:
        output.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        output.writeframes(struct.pack(f'<{len(samples)}h', *samples) if width == 2 else bytes(samples))


class WaveformCompatibilityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def normalize(self, samples, frames=None):
        source = self.root / 'source.wav'
        write_wav(source, samples)
        memory = io.BytesIO()
        with wave.open(memory, 'wb') as output:
            output.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            write_normalized(output, source, len(samples) if frames is None else frames, lambda: None)
        return memory.getvalue()

    def test_normalized_wavs_match_frozen_scalar_algorithm_byte_for_byte(self):
        # SHA-256 values captured from the original scalar implementation, before
        # vectorization. The reference does not share the new numeric operations.
        randomizer = random.Random(20261130)
        fixture_block = 16_384
        cases = [
            ('empty', [], 0, '531cd597b25052b4845ef2f3887dec2183240802a93b6e044960de8ba017caa0'),
            ('silence', [0] * (fixture_block + 7), fixture_block + 7, '020e12a592373780c6a84f3f7572a2445aeb49272d13e46aba9d6f53bb5e0e01'),
            ('one', [-32768], 1, 'd97b23649b384c493e0eddba0a6830fcfc21eec723d6cd8736521d6b43438b6c'),
            ('two', [-32768, 32767], 2, 'e88e2c1084d62792150c9e01a4823d6a802a70c17b0c3ee955f3fa07497f0c71'),
            ('three', [100, -100, 100], 3, 'fcb1615c7fae8ca5e5dd9f1a9c45e0bb8c53cefe7de2dd17643469139497003e'),
            ('tiny_rounding', [1, 2, 3, 4, 5, -5, -4, -3, -2, -1], 10, 'd8c78f2a6c8499500193b17a0a7e0008239db001a1c8c62a1f467914d254d2e9'),
            ('full_scale', [-32768, 32767, 0, 1, -1] * 2_000, 10_000, '2e28ae69ee22ccc222485b30cd8b6d842bd638020d719396ea999f99a0fa3cb3'),
            ('multi_block', [randomizer.randint(-32768, 32767) for _ in range(fixture_block * 2 + 137)], fixture_block * 2 + 137, 'dedb4e395c438c33f19af6028d566cc46d68b835dec9c4d421d9b67201c5b145'),
            ('fade_boundary', [3680, -3680] * (fixture_block + 19), fixture_block * 2 + 38, 'e10a3599ae5fc4bd1fa89816ce70c9e1a3318d350c49eba8a6f31b82acf07bbe'),
            ('prefix', [randomizer.randint(-8000, 8000) for _ in range(fixture_block + 113)], fixture_block + 17, 'dc272bf49610fffbff5e8fcf48a0f290598ada3f83a87d88736dd0e333777668'),
        ]
        for name, samples, frames, expected in cases:
            with self.subTest(name=name):
                result = self.normalize(samples, frames)
                self.assertEqual(hashlib.sha256(result).hexdigest(), expected)
                with wave.open(io.BytesIO(result)) as audio:
                    self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getnframes()), (1, 2, RATE, frames))

    def test_tiny_clips_keep_rounding_and_fade_endpoints(self):
        cases = [([-32768], (-3680,)), ([-32768, 32767], (0, 0)),
                 ([100, -100, 100], (0, -400, 0)),
                 ([1, 2, 3, 4, 5, -5, -4, -3, -2, -1], (0, 2, 5, 10, 16, -16, -10, -5, -2, 0))]
        for samples, expected in cases:
            with self.subTest(samples=samples), wave.open(io.BytesIO(self.normalize(samples))) as audio:
                self.assertEqual(struct.unpack(f'<{len(samples)}h', audio.readframes(len(samples))), expected)

    def test_cancellation_between_output_blocks_preserves_existing_destination(self):
        source = self.root / 'source.wav'
        write_wav(source, [7000, -7000] * (BLOCK + 1))
        original_source = source.read_bytes()
        destination = self.root / 'aligned.wav'
        destination.write_bytes(b'existing output')
        calls = 0

        def checkpoint():
            nonlocal calls
            calls += 1
            # One cue checkpoint, three scan blocks, then one completed output
            # block. Cancellation must be checked before the following block.
            if calls == 6:
                raise InterruptedError('cancelled')

        with self.assertRaisesRegex(InterruptedError, 'cancelled'):
            align([{'id': 'cue', 'start': 0, 'end': 1, 'audio_path': str(source)}], 1,
                  destination, lambda *_: self.fail('retime not needed'), checkpoint)
        self.assertEqual(destination.read_bytes(), b'existing output')
        self.assertEqual(source.read_bytes(), original_source)
        self.assertFalse(destination.with_suffix('.part.wav').exists())

    def test_importing_alignment_does_not_eagerly_import_numpy(self):
        result = subprocess.run([sys.executable, '-B', '-c',
                                 'import sys; import dubbing.alignment; assert "numpy" not in sys.modules'],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))


class IdentityRetimingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'source.wav'
        self.destination = self.root / 'retimed.wav'
        self.media = Media({'ffmpeg_path': str(self.root / 'missing-ffmpeg.exe')})

    def test_speed_one_copies_complete_pcm_without_running_a_tool(self):
        write_wav(self.source, [0, -32768, 32767, 123, -123] * (BLOCK // 2))
        original = self.source.read_bytes()
        self.destination.write_bytes(b'previous result')
        with patch.object(self.media, 'ffmpeg', side_effect=AssertionError('Complete PCM must not run FFmpeg')):
            self.media.retime(self.source, self.destination, 1.0)
        self.assertEqual(self.destination.read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), original)

    def test_speed_one_accepts_complete_pcm_with_an_ancillary_riff_chunk(self):
        write_wav(self.source, [123, -123])
        original = bytearray(self.source.read_bytes())
        extra = b'JUNK' + struct.pack('<I', 3) + b'abc\0'
        original[4:8] = struct.pack('<I', len(original) + len(extra) - 8)
        self.source.write_bytes(original[:12] + extra + original[12:])
        with patch.object(self.media, 'ffmpeg', side_effect=AssertionError('Complete PCM must not run FFmpeg')):
            self.media.retime(self.source, self.destination, 1)
        self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())

    def test_same_source_destination_is_rejected_without_changing_input(self):
        write_wav(self.source, [100, -100])
        original = self.source.read_bytes()
        for speed in (1, 1.2):
            with self.subTest(speed=speed), patch.object(self.media, 'ffmpeg', side_effect=AssertionError('Aliased input must be rejected before conversion')):
                with self.assertRaises(ValueError):
                    self.media.retime(self.source, self.source, speed)
            self.assertEqual(self.source.read_bytes(), original)

    def test_hardlink_destination_is_rejected_without_changing_input(self):
        write_wav(self.source, [100, -100])
        original = self.source.read_bytes()
        try:
            os.link(self.source, self.destination)
        except OSError as error:
            self.skipTest(f'Hardlinks unavailable: {error}')
        with patch.object(self.media, 'ffmpeg', side_effect=AssertionError('Aliased input must be rejected before conversion')):
            with self.assertRaises(ValueError):
                self.media.retime(self.source, self.destination, 1)
        self.assertEqual(self.source.read_bytes(), original)

    def assert_conversion(self, *, speed=1):
        # FFmpeg is the external boundary: malformed/mismatched inputs must still
        # reach conversion, with the PCM format and optional tempo filter intact.
        with patch.object(self.media, 'ffmpeg', side_effect=RuntimeError('conversion boundary')) as convert:
            with self.assertRaisesRegex(RuntimeError, 'conversion boundary'):
                self.media.retime(self.source, self.destination, speed)
        expected = ['-y', '-protocol_whitelist', 'file,pipe', '-i', str(self.source), '-vn']
        if speed != 1:
            expected += ['-af', f'atempo={speed:.8f}']
        expected += ['-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', str(self.destination)]
        convert.assert_called_once_with(expected, timeout=300)
        self.assertFalse(self.destination.exists())

    def test_other_speeds_keep_ffmpeg_tempo_conversion(self):
        write_wav(self.source, [100, -100])
        self.assert_conversion(speed=1.2)

    def test_mismatched_pcm_formats_keep_ffmpeg_conversion(self):
        for params in ({'channels': 2}, {'rate': 16000}, {'width': 1}):
            with self.subTest(params=params):
                write_wav(self.source, [100, 0, 100, 0], **params)
                self.assert_conversion()

    def test_truncated_pcm_data_is_not_trusted_from_header_frame_count(self):
        write_wav(self.source, [100, -100] * 50)
        original = self.source.read_bytes()
        self.source.write_bytes(original[:-12])
        with wave.open(str(self.source)) as wav:
            self.assertEqual(wav.getnframes(), 100)
        self.assert_conversion()

    def test_truncated_riff_container_keeps_ffmpeg_conversion(self):
        write_wav(self.source, [100, -100])
        original = bytearray(self.source.read_bytes())
        original[4:8] = struct.pack('<I', len(original) + 12 - 8)
        self.source.write_bytes(original)
        self.assert_conversion()

    def test_partial_pcm_frame_keeps_ffmpeg_conversion(self):
        write_wav(self.source, [100, -100])
        original = bytearray(self.source.read_bytes())
        original[40:44] = struct.pack('<I', 3)
        self.source.write_bytes(original)
        self.assert_conversion()

    def test_malformed_wave_header_keeps_ffmpeg_conversion(self):
        self.source.write_bytes(b'RIFF\0\0\0\0WAVEbroken')
        self.assert_conversion()

    def test_inconsistent_byte_rate_keeps_ffmpeg_conversion(self):
        write_wav(self.source, [100, -100])
        original = bytearray(self.source.read_bytes())
        original[28:32] = struct.pack('<I', 1)
        self.source.write_bytes(original)
        # wave.open reports only the otherwise-correct format, ignoring byte rate.
        with wave.open(str(self.source)) as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, RATE))
        self.assert_conversion()

    def test_inconsistent_block_alignment_keeps_ffmpeg_conversion(self):
        write_wav(self.source, [100, -100])
        original = bytearray(self.source.read_bytes())
        original[32:34] = struct.pack('<H', 1)
        self.source.write_bytes(original)
        self.assert_conversion()

    def test_non_16bit_format_tag_keeps_ffmpeg_conversion(self):
        write_wav(self.source, [100, -100])
        original = bytearray(self.source.read_bytes())
        original[34:36] = struct.pack('<H', 15)
        self.source.write_bytes(original)
        # wave rounds the declared 15-bit width up to two bytes per sample.
        with wave.open(str(self.source)) as audio:
            self.assertEqual(audio.getsampwidth(), 2)
        self.assert_conversion()


@unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg absent')
class RetimingMediaIntegrationTests(unittest.TestCase):
    def test_speed_one_repairs_inconsistent_fmt_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / 'source.wav', root / 'converted.wav'
            media = Media({'ffmpeg_path': shutil.which('ffmpeg')})
            for start, end, invalid in ((28, 32, struct.pack('<I', 1)), (32, 34, struct.pack('<H', 1))):
                write_wav(source, [1000, -1000] * 100)
                original = bytearray(source.read_bytes())
                original[start:end] = invalid
                source.write_bytes(original)
                media.retime(source, destination, 1)
                repaired = destination.read_bytes()
                fmt_offset = repaired.index(b'fmt ') + 8
                with self.subTest(field_offset=start):
                    self.assertEqual(struct.unpack('<HHIIHH', repaired[fmt_offset:fmt_offset + 16]),
                                     (1, 1, RATE, RATE * 2, 2, 16))
                    self.assertEqual(source.read_bytes(), original)

    def test_nonidentity_tempo_and_format_conversion_still_generate_complete_pcm(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / 'source.wav', root / 'converted.wav'
            media = Media({'ffmpeg_path': shutil.which('ffmpeg')})
            for params, speed in (({'channels': 2, 'rate': RATE}, 1), ({'rate': 16000}, 1),
                                  ({'width': 1, 'rate': RATE}, 1), ({'rate': RATE}, 1.2)):
                channels = params.get('channels', 1)
                rate = params['rate']
                value = 127 if params.get('width') == 1 else 1000
                write_wav(source, [value, 0] * (rate * channels // 2), **params)
                media.retime(source, destination, speed)
                with self.subTest(params=params, speed=speed), wave.open(str(destination)) as audio:
                    self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, RATE))
                    frames = audio.getnframes()
                    self.assertGreater(frames, 0)
                    self.assertEqual(len(audio.readframes(frames)), frames * 2)
                    self.assertAlmostEqual(frames / RATE, 1 / speed, delta=.05)


if __name__ == '__main__':
    unittest.main()
