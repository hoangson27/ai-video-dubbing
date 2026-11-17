"""Backward-compatible voice routing shared by synthesis and project edits."""
import math


VOICE_LABELS = ("male", "female", "unknown")
VOICE_OVERRIDES = ("auto", *VOICE_LABELS)


def normalized_voice_options(options):
    mode = options.get("voice_mode", "single")
    if mode not in ("single", "gender"):
        raise ValueError("Chế độ giọng đọc phải là một giọng hoặc nam/nữ.")
    result = {"voice_mode": mode}
    for key in ("voice", "male_voice", "female_voice"):
        value = options.get(key, "")
        if not isinstance(value, str) or len(value) > 120 or any(ord(char) < 32 for char in value):
            raise ValueError("Mã giọng đọc không hợp lệ.")
        result[key] = value.strip()
    if mode == "gender" and (not result["male_voice"] or not result["female_voice"]):
        raise ValueError("Chọn đủ giọng nam và giọng nữ trước khi xử lý.")
    return result


def selected_voice(item, options):
    if options.get("voice_mode", "single") == "gender":
        override = item.get("voice_gender_override", "auto")
        label = item.get("voice_gender", "unknown") if override == "auto" else override
        if label in ("male", "female"):
            return options[f"{label}_voice"]
    return options.get("voice", "")


def validate_voice_metadata(item):
    if "voice_gender" in item and item["voice_gender"] not in VOICE_LABELS:
        raise ValueError("Nhãn giọng đọc phải là nam, nữ hoặc chưa xác định.")
    if "voice_gender_override" in item and item["voice_gender_override"] not in VOICE_OVERRIDES:
        raise ValueError("Lựa chọn giọng của đoạn không hợp lệ.")
    if "voice_gender_confidence" in item:
        confidence = item["voice_gender_confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Độ tin cậy giọng đọc không hợp lệ.")
    if "voice_gender_key" in item and (not isinstance(item["voice_gender_key"], str) or len(item["voice_gender_key"]) > 128):
        raise ValueError("Thông tin nhận dạng giọng không hợp lệ.")
