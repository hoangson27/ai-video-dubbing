import math
import tempfile
import unittest
from pathlib import Path

from dubbing.presentation import normalize_presentation, presentation_key, write_subtitles


class PresentationTests(unittest.TestCase):
    def test_missing_and_partial_values_receive_independent_defaults(self):
        expected = {
            "audio": {"original_volume": 100, "dubbed_volume": 100},
            "subtitles": {"enabled": False, "font_family": "Arial", "font_size": 48,
                          "color": "#FFFFFF", "outline_color": "#000000", "outline": 2,
                          "shadow": 1, "bold": False, "italic": False,
                          "position": "bottom", "margin_v": 48},
        }
        self.assertEqual(normalize_presentation(), expected)
        self.assertEqual(normalize_presentation({}), expected)
        original = {"audio": {"original_volume": 0}, "subtitles": {"font_family": "Tahoma"}}
        normalized = normalize_presentation(original)
        self.assertEqual(normalized["audio"], {"original_volume": 0, "dubbed_volume": 100})
        self.assertEqual(normalized["subtitles"]["font_family"], "Tahoma")
        normalized["subtitles"]["bold"] = True
        self.assertEqual(original, {"audio": {"original_volume": 0}, "subtitles": {"font_family": "Tahoma"}})
        self.assertFalse(normalize_presentation()["subtitles"]["bold"])

    def test_unknown_keys_and_non_object_sections_are_rejected(self):
        for value in ([], "bad", False, {"other": 1}, {"audio": None}, {"subtitles": []},
                      {"audio": {"volume": 50}}, {"subtitles": {"alignment": 2}}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_presentation(value)

    def test_numbers_are_finite_and_bounded_without_coercing_strings_or_booleans(self):
        bounds = [("audio", "original_volume", 0, 100), ("audio", "dubbed_volume", 0, 100),
                  ("subtitles", "font_size", 12, 120), ("subtitles", "outline", 0, 8),
                  ("subtitles", "shadow", 0, 8), ("subtitles", "margin_v", 0, 300)]
        for section, field, minimum, maximum in bounds:
            for value in (minimum, maximum, (minimum + maximum) / 2):
                with self.subTest(field=field, value=value):
                    self.assertEqual(normalize_presentation({section: {field: value}})[section][field], value)
            for value in (minimum - .1, maximum + .1, 10 ** 1000, math.nan, math.inf, -math.inf, True, "50", None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    normalize_presentation({section: {field: value}})

    def test_subtitle_options_reject_unsafe_or_wrongly_typed_values(self):
        invalid = {"enabled": (0, "false", None), "bold": (1, "true"), "italic": (1, []),
                   "font_family": ("Comic Sans MS", "Arial,Other", "Arial\nStyle: Evil"),
                   "position": ("left", "BOTTOM", 2),
                   "color": ("white", "#FFF", "#FFFFFF00", "#000000\n", 123),
                   "outline_color": ("&H000000", "#GGGGGG")}
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    normalize_presentation({"subtitles": {field: value}})
        for font in ("Arial", "Segoe UI", "Tahoma", "Times New Roman"):
            self.assertEqual(normalize_presentation({"subtitles": {"font_family": font}})["subtitles"]["font_family"], font)

    def test_key_is_canonical_and_changes_for_presentation_edits(self):
        self.assertEqual(presentation_key(None), presentation_key({"audio": {"dubbed_volume": 100.0}}))
        self.assertEqual(presentation_key({"subtitles": {"color": "#aabbcc"}}),
                         presentation_key({"subtitles": {"color": "#AABBCC"}}))
        self.assertEqual(len(presentation_key(None)), 64)
        for value in ({"audio": {"original_volume": 0}}, {"audio": {"dubbed_volume": 0}},
                      {"subtitles": {"enabled": True}}, {"subtitles": {"margin_v": 80}}):
            self.assertNotEqual(presentation_key(value), presentation_key(None))

    def test_ass_and_srt_preserve_translated_vietnamese_and_timing(self):
        with tempfile.TemporaryDirectory() as temporary:
            ass, srt = Path(temporary) / "phụ đề.ass", Path(temporary) / "phụ đề.srt"
            segments = [{"start": 1.23, "end": 2.56, "text": "source", "translation": "Xin chào, Việt Nam!\nDòng hai"},
                        {"start": 3661.0, "end": 3662.0, "translation": "Tạm biệt"}]
            style = {"subtitles": {"font_family": "Tahoma", "font_size": 60, "color": "#123456",
                                   "outline_color": "#ABCDEF", "outline": 3, "shadow": 2,
                                   "bold": True, "italic": True, "position": "top", "margin_v": 72}}
            write_subtitles(segments, style, ass, srt)
            content = ass.read_text(encoding="utf-8")
            self.assertIn("PlayResX: 1920\nPlayResY: 1080", content)
            self.assertIn("Style: Default,Tahoma,60,&H00563412", content)
            self.assertIn("&H00EFCDAB", content)
            self.assertIn(",-1,-1,", content)
            self.assertIn(",3,2,8,", content)
            self.assertIn(",72,1\n", content)
            self.assertIn("Dialogue: 0,0:00:01.23,0:00:02.56,Default,,0,0,0,,Xin chào, Việt Nam!\\NDòng hai", content)
            self.assertIn("Dialogue: 0,1:01:01.00,1:01:02.00", content)
            self.assertEqual(srt.read_text(encoding="utf-8"),
                             "1\n00:00:01,230 --> 00:00:02,560\nXin chào, Việt Nam!\nDòng hai\n\n"
                             "2\n01:01:01,000 --> 01:01:02,000\nTạm biệt\n")

    def test_ass_cannot_inject_override_drawing_or_new_events(self):
        with tempfile.TemporaryDirectory() as temporary:
            ass = Path(temporary) / "safe.ass"
            text = "Tiếng Việt {\\p1}m 0 0 l 99 99{\\p0}\\N\\h\r\nDialogue: fake\x00"
            write_subtitles([{"start": 0, "end": 1, "translation": text}], None, ass)
            dialogue = [line for line in ass.read_text(encoding="utf-8").splitlines() if line.startswith("Dialogue:")]
            self.assertEqual(len(dialogue), 1)
            payload = dialogue[0].split(",", 9)[9]
            self.assertIn("Tiếng Việt", payload)
            self.assertNotIn("{", payload)
            self.assertNotIn("}", payload)
            self.assertNotIn("\\p", payload)
            self.assertNotIn("\\h", payload)
            self.assertEqual(payload.count("\\N"), 1)
            self.assertNotIn("\x00", payload)

    def test_position_alignment_and_text_fallback_are_supported(self):
        with tempfile.TemporaryDirectory() as temporary:
            ass = Path(temporary) / "position.ass"
            for position, alignment in (("top", 8), ("middle", 5), ("bottom", 2)):
                write_subtitles([{"start": 0, "end": 1, "text": "Fallback"}],
                                {"subtitles": {"position": position}}, ass)
                style = next(line for line in ass.read_text(encoding="utf-8").splitlines() if line.startswith("Style:"))
                self.assertEqual(style.split(",")[18], str(alignment))
                self.assertIn("Fallback", ass.read_text(encoding="utf-8"))

    def test_invalid_timings_do_not_create_sidecars(self):
        with tempfile.TemporaryDirectory() as temporary:
            ass, srt = Path(temporary) / "invalid.ass", Path(temporary) / "invalid.srt"
            for start, end in ((-1, 1), (1, 1), (2, 1), (math.nan, 1), (0, math.inf), (True, 2), ("0", 2)):
                with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                    write_subtitles([{"start": start, "end": end, "translation": "Test"}], None, ass, srt)
                self.assertFalse(ass.exists())
                self.assertFalse(srt.exists())


if __name__ == "__main__":
    unittest.main()
