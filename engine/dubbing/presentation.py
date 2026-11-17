"""Validated project presentation and safe translated subtitle sidecars."""
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path


_DEFAULTS = {
    "audio": {"original_volume": 100, "dubbed_volume": 100},
    "subtitles": {
        "enabled": False, "font_family": "Arial", "font_size": 48,
        "color": "#FFFFFF", "outline_color": "#000000", "outline": 2,
        "shadow": 1, "bold": False, "italic": False,
        "position": "bottom", "margin_v": 48,
    },
}
_FONTS = ("Arial", "Segoe UI", "Tahoma", "Times New Roman")
_ALIGNMENTS = {"top": 8, "middle": 5, "bottom": 2}
_RANGES = {
    "original_volume": (0, 100), "dubbed_volume": (0, 100),
    "font_size": (12, 120), "outline": (0, 8), "shadow": (0, 8),
    "margin_v": (0, 300),
}


def _object(value, allowed, label):
    if not isinstance(value, dict) or any(key not in allowed for key in value):
        raise ValueError(f"{label} must be an object containing only: {', '.join(allowed)}")


def _number(value, label, minimum=0, maximum=None):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or (isinstance(value, float) and not math.isfinite(value)) or value < minimum
            or (maximum is not None and value > maximum)):
        raise ValueError(f"Invalid numeric value for {label}")
    return int(value) if value == int(value) else value


def normalize_presentation(value=None):
    """Merge partial settings with defaults; reject unknown or unsafe settings."""
    if value is None:
        value = {}
    _object(value, _DEFAULTS, "presentation")
    result = {section: dict(defaults) for section, defaults in _DEFAULTS.items()}
    for section, supplied in value.items():
        _object(supplied, _DEFAULTS[section], f"presentation.{section}")
        for field, setting in supplied.items():
            label = f"presentation.{section}.{field}"
            if field in _RANGES:
                setting = _number(setting, label, *_RANGES[field])
            elif field in ("enabled", "bold", "italic"):
                if type(setting) is not bool:
                    raise ValueError(f"{label} must be a boolean")
            elif field in ("color", "outline_color"):
                if not isinstance(setting, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", setting):
                    raise ValueError(f"{label} must be a #RRGGBB color")
                setting = setting.upper()
            elif field == "font_family":
                if setting not in _FONTS:
                    raise ValueError(f"{label} must be an allowed font")
            elif field == "position":
                if not isinstance(setting, str) or setting not in _ALIGNMENTS:
                    raise ValueError(f"{label} must be top, middle or bottom")
            result[section][field] = setting
    return result


def presentation_key(value):
    """Return a stable identity for equivalent normalized presentation settings."""
    payload = json.dumps(normalize_presentation(value), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _text(value):
    if not isinstance(value, str):
        raise ValueError("Subtitle text must be a string")
    # Normalize every line separator before filtering control characters. Keep
    # Unicode letters/diacritics and visible punctuation unchanged in the SRT.
    return "\n".join("".join(char for char in line if unicodedata.category(char) != "Cc")
                     for line in value.splitlines())


def _ass_text(value):
    # ASS has no reliable general-purpose escape for arbitrary override blocks.
    # Visible fullwidth equivalents make user text inert, including \p drawings
    # and literal \N, while the only live escape is our own newline separator.
    return value.translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})).replace("\n", "\\N")


def _stamp(units, precision, separator):
    seconds, fraction = divmod(units, 10 ** precision)
    minutes, second = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    hours = str(hour) if precision == 2 else f"{hour:02}"
    return f"{hours}:{minute:02}:{second:02}{separator}{fraction:0{precision}}"


def _ass_color(value):
    return f"&H00{value[5:7]}{value[3:5]}{value[1:3]}"


def write_subtitles(segments, presentation, ass_path, srt_path=None):
    """Write styled ASS and an optional plain UTF-8 SRT using project time zero."""
    style = normalize_presentation(presentation)["subtitles"]
    dialogue, cues = [], []
    for index, segment in enumerate(segments, 1):
        start = _number(segment["start"], "subtitle start")
        end = _number(segment["end"], "subtitle end")
        if end <= start:
            raise ValueError("Subtitle end must be after its start")
        text = _text(segment.get("translation", segment.get("text", "")))
        start_cs = round(start * 100)
        end_cs = max(start_cs + 1, round(end * 100))
        dialogue.append(f"Dialogue: 0,{_stamp(start_cs, 2, '.')},{_stamp(end_cs, 2, '.')},"
                        f"Default,,0,0,0,,{_ass_text(text)}")
        cues.append(f"{index}\n{_stamp(round(start * 1000), 3, ',')} --> "
                    f"{_stamp(round(end * 1000), 3, ',')}\n{text}")
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n"
        "WrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{style['font_family']},{style['font_size']},{_ass_color(style['color'])},"
        f"{_ass_color(style['color'])},{_ass_color(style['outline_color'])},&H80000000,"
        f"{-int(style['bold'])},{-int(style['italic'])},0,0,100,100,0,0,1,"
        f"{style['outline']},{style['shadow']},{_ALIGNMENTS[style['position']]},48,48,{style['margin_v']},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    Path(ass_path).write_text(header + "\n".join(dialogue) + "\n", encoding="utf-8")
    if srt_path is not None:
        Path(srt_path).write_text("\n\n".join(cues) + "\n", encoding="utf-8")
