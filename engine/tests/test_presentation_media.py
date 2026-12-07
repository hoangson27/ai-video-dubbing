"""Model-free, real-FFmpeg acceptance tests for project presentation rendering."""
import math
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

from dubbing.media import Media
from dubbing.presentation_media import render_presentation


ROOT = Path(__file__).resolve().parents[2]
FFMPEG = ROOT / ".dev/tools/ffmpeg/bin/ffmpeg.exe"
FFPROBE = FFMPEG.with_name("ffprobe.exe")
if not FFMPEG.is_file():
    FFMPEG = Path(shutil.which("ffmpeg") or "missing-ffmpeg")
    FFPROBE = Path(shutil.which("ffprobe") or "missing-ffprobe")


def run_ffmpeg(*args):
    return subprocess.run([str(FFMPEG), "-hide_banner", "-v", "error", "-nostdin", *map(str, args)],
                          capture_output=True, check=True).stdout


def sine_wav(path, seconds, frequencies=(880,), amplitude=0.1):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((len(frequencies), 2, 48000, 0, "NONE", "not compressed"))
        samples = array("h", (round(32767 * amplitude * math.sin(2 * math.pi * frequency * frame / 48000))
                              for frame in range(round(seconds * 48000)) for frequency in frequencies))
        wav.writeframes(samples.tobytes())


def decoded(path):
    raw = run_ffmpeg("-i", path, "-map", "0:a:0", "-f", "f32le", "-acodec", "pcm_f32le",
                     "-ar", "48000", "-ac", "2", "pipe:1")
    return array("f", raw)


def amplitude(samples, frequency, channel=0, start=0.3, duration=0.5):
    first, count = round(start * 48000), round(duration * 48000)
    selected = samples[2 * first + channel:2 * (first + count):2]
    sine = sum(value * math.sin(2 * math.pi * frequency * index / 48000) for index, value in enumerate(selected))
    cosine = sum(value * math.cos(2 * math.pi * frequency * index / 48000) for index, value in enumerate(selected))
    return 2 * math.hypot(sine, cosine) / len(selected)


@unittest.skipUnless(FFMPEG.is_file() and FFPROBE.is_file(), "FFmpeg/FFprobe absent")
class PresentationMediaTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / ".verification"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="presentation-", dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.media = Media({"ffmpeg_path": str(FFMPEG), "ffprobe_path": str(FFPROBE)})
        self.source = self.root / "source.mkv"
        self.dubbed = self.root / "dubbed.wav"
        self.original_audio = self.root / "original.wav"
        sine_wav(self.original_audio, 2, (440, 660))
        sine_wav(self.dubbed, 2)
        run_ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=12:d=2", "-i", self.original_audio,
                   "-c:v", "mpeg4", "-c:a", "pcm_s16le", self.source)
        self.metadata = self.media.probe(self.source)

    def render(self, name="result.mp4", presentation=None, **kwargs):
        output = self.root / name
        render_presentation(self.media, self.source, self.metadata, self.dubbed, output,
                            presentation or {}, **kwargs)
        return output

    def test_independent_80_90_levels_retain_original_stereo_and_video_packets(self):
        before = self.source.read_bytes()
        output = self.render(presentation={"audio": {"original_volume": 80, "dubbed_volume": 90}})
        samples = decoded(output)
        self.assertAlmostEqual(amplitude(samples, 440, 0), 0.08, delta=0.004)
        self.assertAlmostEqual(amplitude(samples, 660, 1), 0.08, delta=0.004)
        self.assertLess(amplitude(samples, 440, 1), 0.003)
        self.assertLess(amplitude(samples, 660, 0), 0.003)
        self.assertAlmostEqual(amplitude(samples, 880, 0), 0.09, delta=0.004)
        self.assertAlmostEqual(amplitude(samples, 880, 1), 0.09, delta=0.004)
        self.assertEqual(self.media.packet_digest(output), self.media.packet_digest(self.source))
        self.assertEqual(before, self.source.read_bytes())

    def test_defaults_keep_unscaled_original_and_dubbed_audio(self):
        samples = decoded(self.render())
        self.assertAlmostEqual(amplitude(samples, 440), 0.1, delta=0.004)
        self.assertAlmostEqual(amplitude(samples, 880), 0.1, delta=0.004)

    def test_elastic_export_preserves_frames_and_warps_source_audio_with_subtitles(self):
        from dubbing.alignment import align
        from dubbing.elastic_timing import alignment_timeline
        from dubbing.presentation import write_subtitles

        speech = self.root / 'long.wav'
        sine_wav(speech, 2.2)
        row = {'id': 'speech', 'start': .25, 'end': .75, 'audio_path': str(speech),
               'audio_key': 'speech-1', 'translation': 'Lời đọc tiếng Việt.'}
        result = align([row], 2, self.dubbed, self.media.retime, lambda: None, elastic=True)
        timeline = alignment_timeline(result.report, 2)
        self.assertIsNotNone(timeline)
        self.assertGreater(timeline.output_frames, 96000)
        self.assertEqual(result.report['summary']['blocked'], 0)
        subtitles = self.root / 'elastic.ass'
        presentation = {'subtitles': {'enabled': True}}
        shifted = timeline.captions([row])[0]
        self.assertGreater(shifted['end'], row['end'])
        write_subtitles([shifted], presentation, subtitles)
        output = self.render(presentation=presentation, subtitle_path=subtitles, timeline=timeline)
        metadata = self.media.probe(output)
        self.assertEqual(metadata['video_frames'], self.metadata['video_frames'])
        self.assertAlmostEqual(metadata['duration'], timeline.output_frames / 48000, delta=.10)
        audio = decoded(output)
        self.assertGreater(amplitude(audio, 440, start=.4, duration=.35), .05)
        self.assertGreater(amplitude(audio, 880, start=.4, duration=.35), .04)
        self.assertAlmostEqual(len(audio) / 96000, timeline.output_frames / 48000, delta=.10)

    def test_elastic_export_accepts_a_ten_millisecond_original_audio_span(self):
        from dubbing.elastic_timing import ElasticTimeline

        timeline = ElasticTimeline(96000, [(48000, 48480, 58920)])
        duration = timeline.output_frames / 48000
        sine_wav(self.dubbed, duration)

        output = self.render(timeline=timeline)

        metadata = self.media.probe(output)
        audio = decoded(output)
        self.assertEqual(metadata['video_frames'], self.metadata['video_frames'])
        self.assertAlmostEqual(metadata['duration'], duration, delta=.05)
        self.assertAlmostEqual(len(audio) / 96000, duration, delta=.03)
        self.assertAlmostEqual(amplitude(audio, 440, start=.3, duration=.3), .1, delta=.005)
        self.assertAlmostEqual(amplitude(audio, 660, channel=1, start=2.55, duration=.3), .1, delta=.005)
        self.assertAlmostEqual(amplitude(audio, 880, start=1.5, duration=.3), .1, delta=.005)

    def test_zero_levels_mute_each_input_and_both_preserve_duration(self):
        for original, dubbed in ((0, 90), (80, 0), (0, 0)):
            with self.subTest(original=original, dubbed=dubbed):
                output = self.render(f"levels-{original}-{dubbed}.mp4",
                                     {"audio": {"original_volume": original, "dubbed_volume": dubbed}})
                samples = decoded(output)
                self.assertAlmostEqual(amplitude(samples, 440), original / 1000, delta=0.004)
                self.assertAlmostEqual(amplitude(samples, 880), dubbed / 1000, delta=0.004)
                self.assertAlmostEqual(self.media.probe(output)["duration"], 2, delta=0.02)
                self.assertGreaterEqual(len(samples), 2 * 48000 * 1.99)

    def test_silent_source_still_has_full_length_dubbed_track(self):
        silent = self.root / "silent.mp4"
        run_ffmpeg("-i", self.source, "-map", "0:v:0", "-c:v", "copy", silent)
        self.source, self.metadata = silent, self.media.probe(silent)
        samples = decoded(self.render(presentation={"audio": {"original_volume": 100, "dubbed_volume": 90}}))
        self.assertAlmostEqual(amplitude(samples, 880), 0.09, delta=0.004)

    def test_selected_absolute_audio_stream_is_used(self):
        alternate = self.root / "alternate.wav"
        sine_wav(alternate, 2, (1100, 1300))
        multiple = self.root / "multiple.mkv"
        run_ffmpeg("-i", self.source, "-i", alternate, "-map", "0:v", "-map", "0:a", "-map", "1:a",
                   "-c", "copy", multiple)
        self.source, self.metadata = multiple, self.media.probe(multiple)
        samples = decoded(self.render(presentation={"audio": {"original_volume": 80, "dubbed_volume": 0}}, audio_track=2))
        self.assertAlmostEqual(amplitude(samples, 1100), 0.08, delta=0.004)
        self.assertLess(amplitude(samples, 440), 0.003)

    def test_original_delay_and_nonzero_video_start_are_preserved(self):
        delayed = self.root / "delayed.mkv"
        run_ffmpeg("-copyts", "-itsoffset", "1", "-f", "lavfi", "-i", "color=black:s=320x180:r=12:d=2",
                   "-itsoffset", "1.55", "-i", self.original_audio, "-c:v", "mpeg4", "-c:a", "pcm_s16le", delayed)
        self.source, self.metadata = delayed, self.media.probe(delayed)
        self.assertAlmostEqual(self.metadata["video_start"], 1, delta=0.02)
        output = self.render(presentation={"audio": {"dubbed_volume": 0}})
        samples = decoded(output)
        self.assertLess(max(map(abs, samples[:round(0.45 * 48000) * 2])), 0.003)
        self.assertAlmostEqual(amplitude(samples, 440, start=0.65), 0.1, delta=0.004)
        self.assertAlmostEqual(self.media.probe(output)["duration"], 2, delta=0.02)

    def test_source_audio_before_video_is_trimmed_to_video_time_zero(self):
        # Audio changes frequency at absolute t=1, exactly when the video starts.
        with wave.open(str(self.original_audio), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(array("h", (round(3276.7 * math.sin(2 * math.pi * (440 if frame < 48000 else 1100) * frame / 48000))
                                        for frame in range(3 * 48000))).tobytes())
        early = self.root / "early.mkv"
        run_ffmpeg("-copyts", "-itsoffset", "1", "-f", "lavfi", "-i", "color=black:s=320x180:r=12:d=2",
                   "-i", self.original_audio, "-c:v", "libx264", "-c:a", "pcm_s16le", early)
        self.source, self.metadata = early, self.media.probe(early)
        output = self.render(presentation={"audio": {"dubbed_volume": 0}})
        samples = decoded(output)
        self.assertAlmostEqual(amplitude(samples, 1100), 0.1, delta=0.004)
        self.assertLess(amplitude(samples, 440), 0.003)
        self.assertEqual(self.media.packet_digest(self.source), self.media.packet_digest(output))

    def test_peak_limiter_prevents_summed_clipping_without_boosting_quiet_audio(self):
        sine_wav(self.original_audio, 2, (880, 880), amplitude=0.8)
        sine_wav(self.dubbed, 2, amplitude=0.8)
        loud = self.root / "loud.mkv"
        run_ffmpeg("-i", self.source, "-i", self.original_audio, "-map", "0:v", "-map", "1:a",
                   "-c", "copy", loud)
        self.source, self.metadata = loud, self.media.probe(loud)
        samples = decoded(self.render())
        # AAC can overshoot the PCM limiter's 0.95 ceiling slightly.
        self.assertLess(max(map(abs, samples[round(0.2 * 48000) * 2:])), 1.05)
        self.assertGreater(amplitude(samples, 880), 0.75)

    def test_preview_seek_uses_same_audio_timeline_and_small_h264(self):
        # Dubbed amplitude changes at a time that is deliberately not a keyframe.
        with wave.open(str(self.dubbed), "rb") as wav:
            samples = array("h", wav.readframes(wav.getnframes()))
        samples[:round(0.63 * 48000)] = array("h", [0] * round(0.63 * 48000))
        with wave.open(str(self.dubbed), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(samples.tobytes())
        output = self.render(presentation={"audio": {"original_volume": 0}}, start=0.37, duration=1.0)
        info, audio = self.media.probe(output), decoded(output)
        self.assertEqual(info["codec"], "h264")
        self.assertLessEqual(info["width"], 960)
        self.assertAlmostEqual(info["duration"], 1, delta=0.09)
        self.assertLess(max(map(abs, audio[:round(0.20 * 48000) * 2])), 0.003)
        self.assertAlmostEqual(amplitude(audio, 880, start=0.35), 0.1, delta=0.004)

    def test_preview_scales_large_video_and_selects_frame_at_requested_time(self):
        large = self.root / "large.mkv"
        run_ffmpeg("-f", "lavfi", "-i", "color=red:s=1920x1080:r=12:d=1",
                   "-f", "lavfi", "-i", "color=blue:s=1920x1080:r=12:d=1",
                   "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                   "-c:v", "libx264", "-preset", "ultrafast", large)
        self.source, self.metadata = large, self.media.probe(large)
        output = self.render(start=1.13, duration=0.6)
        info = self.media.probe(output)
        self.assertEqual((info["width"], info["height"]), (960, 540))
        pixels = run_ffmpeg("-i", output, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1")
        self.assertLess(pixels[0], 10)
        self.assertGreater(pixels[2], 200)

    def test_progress_is_monotone_and_finishes_at_one(self):
        progress = []
        self.render(on_progress=progress.append)
        self.assertTrue(progress)
        self.assertEqual(progress[-1], 1.0)
        self.assertEqual(progress, sorted(progress))

    def test_rotated_source_uses_display_dimensions_for_preview_and_styled_export(self):
        from dubbing.presentation import write_subtitles
        base, rotated = self.root / "base.mp4", self.root / "rotated.mp4"
        run_ffmpeg("-i", self.source, "-map", "0:v:0", "-c", "copy", base)
        run_ffmpeg("-display_rotation:v:0", "90", "-i", base, "-c", "copy", rotated)
        self.source, self.metadata = rotated, self.media.probe(rotated)
        ass = self.root / "rotated.ass"
        settings = {"subtitles": {"enabled": True}}
        write_subtitles([{"start": 0, "end": 2, "translation": "Xin chào"}], settings, ass)
        styled = self.render("styled.mp4", settings, subtitle_path=ass)
        preview = self.render("preview.mp4", start=0.2, duration=1)
        copied = self.render("copied.mp4")
        for path in (styled, preview):
            with self.subTest(path=path):
                info = self.media.probe(path)
                self.assertEqual((info["width"], info["height"]), (180, 320))
                self.assertEqual((info.get("display_width", info["width"]),
                                  info.get("display_height", info["height"])), (180, 320))
        self.assertEqual(self.media.packet_digest(copied), self.media.packet_digest(rotated))
        self.assertEqual((self.media.probe(copied)["width"], self.media.probe(copied)["height"]), (320, 180))

    def test_preview_of_vfr_region_keeps_local_frame_timing(self):
        variable = self.root / "variable.mp4"
        run_ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=20:d=2",
                   "-vf", "select='if(lt(t,1),not(mod(n,2)),1)'", "-fps_mode", "vfr", "-c:v", "libx264", variable)
        self.source, self.metadata = variable, self.media.probe(variable)
        self.assertAlmostEqual(self.metadata["fps"], 15, delta=0.01)
        output = self.render(start=0.1, duration=0.8)
        info = self.media.probe(output)
        self.assertEqual(info["video_frames"], 8)
        self.assertAlmostEqual(info["duration"], 0.8, delta=0.05)

    def test_old_rotated_metadata_is_enriched_locally_without_mutating_saved_metadata(self):
        base, rotated = self.root / "legacy-base.mp4", self.root / "legacy-rotated.mp4"
        run_ffmpeg("-i", self.source, "-map", "0:v:0", "-c", "copy", base)
        run_ffmpeg("-display_rotation:v:0", "90", "-i", base, "-c", "copy", rotated)
        self.source = rotated
        self.metadata = {key: value for key, value in self.media.probe(rotated).items()
                         if key not in ("rotation", "display_width", "display_height")}
        saved_metadata = dict(self.metadata)
        output = self.render(start=0.2, duration=1)
        info = self.media.probe(output)
        self.assertEqual((info["width"], info["height"]), (180, 320))
        from dubbing.presentation import write_subtitles
        ass = self.root / "legacy.ass"
        settings = {"subtitles": {"enabled": True}}
        write_subtitles([{"start": 0, "end": 2, "translation": "Xin chào"}], settings, ass)
        styled = self.render("legacy-styled.mp4", settings, subtitle_path=ass)
        styled_info = self.media.probe(styled)
        self.assertEqual((styled_info["width"], styled_info["height"]), (180, 320))
        self.assertEqual(self.metadata, saved_metadata)

    def test_late_preview_seeks_inputs_and_preserves_offset_audio_and_ass_timing(self):
        sine_wav(self.original_audio, 12, (440, 660))
        sine_wav(self.dubbed, 12)
        with wave.open(str(self.dubbed), "rb") as wav:
            samples = array("h", wav.readframes(wav.getnframes()))
        samples[:round(8.63 * 48000)] = array("h", [0] * round(8.63 * 48000))
        with wave.open(str(self.dubbed), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(samples.tobytes())
        offset = self.root / "long-offset.mkv"
        run_ffmpeg("-copyts", "-itsoffset", "1", "-f", "lavfi", "-i", "color=black:s=320x180:r=12:d=12",
                   "-itsoffset", "1.55", "-i", self.original_audio, "-c:v", "libx264", "-c:a", "pcm_s16le", offset)
        self.source, self.metadata = offset, self.media.probe(offset)
        from dubbing.presentation import write_subtitles
        ass = self.root / "late.ass"
        settings = {"audio": {"original_volume": 80, "dubbed_volume": 90},
                    "subtitles": {"enabled": True, "font_size": 120, "color": "#FFFF00", "position": "middle"}}
        write_subtitles([{"start": 8.75, "end": 9.75, "translation": "Xin chào"}], settings, ass)
        commands, real_popen = [], subprocess.Popen

        def capture(command, **kwargs):
            commands.append(command)
            return real_popen(command, **kwargs)

        with patch("dubbing.presentation_media.subprocess.Popen", side_effect=capture):
            output = self.render(presentation=settings, subtitle_path=ass, start=8.37, duration=1)
        # A late preview must seek the source before decoding, with bounded pre-roll.
        command = next(command for command in commands if "-filter_complex" in command)
        source_args = command[:command.index(str(self.source))]
        self.assertIn("-ss", source_args)
        self.assertGreaterEqual(float(source_args[source_args.index("-ss") + 1]), 7.36)
        audio = decoded(output)
        self.assertAlmostEqual(amplitude(audio, 440, start=0.1), 0.08, delta=0.004)
        self.assertLess(amplitude(audio, 880, start=0.03, duration=0.15), 0.003)
        self.assertAlmostEqual(amplitude(audio, 880, start=0.35), 0.09, delta=0.004)
        pixels = run_ffmpeg("-ss", "0.6", "-i", output, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1")
        self.assertGreater(sum(1 for index in range(0, len(pixels), 3)
                               if pixels[index] > 100 and pixels[index + 1] > 100 and pixels[index + 2] < 80), 100)

    def test_styled_ass_handles_windows_unicode_apostrophe_paths_and_preview_timing(self):
        directory = self.root / "phụ đề ' [x], font"
        directory.mkdir()
        ass = directory / "lời ' [x],.ass"
        ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n"
                       "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                       "Style: Default,Arial,120,&H0000FFFF,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,5,10,10,10,1\n"
                       "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                       "Dialogue: 0,0:00:00.75,0:00:01.75,Default,,0,0,0,,Xin chào\n", encoding="utf-8")
        output = self.render(presentation={"subtitles": {"enabled": True}}, subtitle_path=ass)
        self.assertEqual(self.media.probe(output)["codec"], "h264")
        preview = self.render("preview.mp4", {"subtitles": {"enabled": True}}, subtitle_path=ass,
                              start=1, duration=0.5)
        pixels = run_ffmpeg("-i", preview, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1")
        yellow = sum(1 for index in range(0, len(pixels), 3)
                     if pixels[index] > 100 and pixels[index + 1] > 100 and pixels[index + 2] < 80)
        self.assertGreater(yellow, 100)

    def test_cancellation_terminates_and_reaps_own_child_without_output(self):
        class Cancelled(Exception):
            pass

        children = []
        real_popen = subprocess.Popen

        def capture(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            children.append(process)
            return process

        def checkpoint():
            if children:
                raise Cancelled("cancelled fixture")

        output = self.root / "cancelled.mp4"
        with patch("dubbing.presentation_media.subprocess.Popen", side_effect=capture):
            with self.assertRaises(Cancelled):
                render_presentation(self.media, self.source, self.metadata, self.dubbed, output, {}, checkpoint=checkpoint)
        self.assertTrue(children)
        self.assertTrue(all(child.poll() is not None for child in children))
        self.assertFalse(output.exists())

    def test_destination_never_overwrites_any_input_or_existing_file(self):
        destination = self.root / "exists.mp4"
        destination.write_bytes(b"preserve")
        for path in (destination, self.source, self.dubbed):
            with self.subTest(path=path), self.assertRaises(ValueError):
                render_presentation(self.media, self.source, self.metadata, self.dubbed, path, {})
        self.assertEqual(destination.read_bytes(), b"preserve")


if __name__ == "__main__":
    unittest.main()
