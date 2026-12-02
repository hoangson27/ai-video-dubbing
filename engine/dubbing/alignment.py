import math
import wave
from pathlib import Path

RATE = 48_000
MAX_FIT_SPEED = 1.30
MAX_TAIL_GAP = 0.75
TIMING_TOLERANCE = round(RATE * 0.02)
BLOCK = 16_384


def frame_count(path: Path) -> int:
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
            raise ValueError(f"WAV phải là PCM mono 16-bit, {RATE} Hz: {path.name}")
        return wav.getnframes()


def write_silence(output, frames, checkpoint):
    silence = bytes(2 * BLOCK)
    while frames:
        checkpoint()
        length = min(BLOCK, frames)
        output.writeframesraw(silence[:2 * length])
        frames -= length


def write_normalized(output, path, frames, checkpoint):
    import numpy as np

    peak = 0
    power = 0
    with wave.open(str(path), "rb") as wav:
        for offset in range(0, frames, BLOCK):
            checkpoint()
            samples = np.frombuffer(wav.readframes(min(BLOCK, frames - offset)), dtype='<i2').astype(np.int64)
            peak = max(peak, int(np.abs(samples).max(initial=0)))
            # PCM16 squares and a BLOCK-sized reduction fit int64; accumulate
            # block totals as Python integers so long clips cannot overflow.
            power += int(np.sum(samples * samples, dtype=np.int64))
        if not peak:
            write_silence(output, frames, checkpoint)
            return
        gain = min(4.0, 3_680 / math.sqrt(power / frames), 29_200 / peak)
        fade = min(frames // 2, round(0.04 * RATE))
        wav.rewind()
        for offset in range(0, frames, BLOCK):
            checkpoint()
            samples = np.frombuffer(wav.readframes(min(BLOCK, frames - offset)), dtype='<i2')
            if fade:
                positions = np.arange(offset, offset + samples.size, dtype=np.float64)
                envelope = np.minimum(1.0, np.minimum(positions / fade, (frames - 1 - positions) / fade))
            else:
                envelope = 1.0
            # Preserve the scalar multiplication order and round-to-even before
            # converting back to little-endian PCM16.
            output.writeframesraw(np.rint(samples * gain * envelope).astype('<i2').tobytes())


def align(segments: list[dict], duration: float, destination: Path, retime, checkpoint, *, fit_speech_to_cues: bool = False) -> dict[str, str]:
    """Lay out PCM audio in non-overlapping video-relative slots."""
    total = round(duration * RATE)
    if total <= 0 or 2 * total >= (2**32 - 44):
        raise ValueError("Thời lượng vượt giới hạn của WAV PCM 48 kHz.")
    ordered = sorted(segments, key=lambda row: (row["start"], row["end"]))
    warnings = {}
    temporary = destination.with_suffix(".part.wav")
    fitted = destination.with_suffix(".fit.wav")
    cursor = 0
    try:
        with wave.open(str(temporary), "wb") as output:
            output.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for index, segment in enumerate(ordered):
                checkpoint()
                start = max(cursor, min(total, round(segment["start"] * RATE)))
                end = min(total, round(segment["end"] * RATE))
                next_start = round(ordered[index + 1]["start"] * RATE) if index + 1 < len(ordered) else total
                notes = []
                if next_start < end:
                    notes.append("Trùng thời gian với đoạn kế tiếp.")
                original_capacity = min(end, next_start) - start
                capacity = min(total, next_start, end + round(MAX_TAIL_GAP * RATE)) - start
                if capacity > 0:
                    source = Path(segment["audio_path"])
                    length = frame_count(source)
                    target = capacity
                    if fit_speech_to_cues and original_capacity > 0 and length - original_capacity > TIMING_TOLERANCE:
                        target = original_capacity
                    if length > target:
                        speed = min(MAX_FIT_SPEED, length / target)
                        retime(source, fitted, speed)
                        if fitted.is_file():
                            source = fitted
                            length = frame_count(fitted)
                        if length > capacity:
                            if length - capacity > TIMING_TOLERANCE:
                                notes.append("Lời đọc vượt khung và đã được cắt. Hãy rút ngắn bản dịch.")
                            length = capacity
                    used_gap = max(0, length - max(0, original_capacity))
                    if used_gap > TIMING_TOLERANCE:
                        notes.append(f'Lời đọc dùng thêm {used_gap / RATE:.3f} giây khoảng nghỉ sau đoạn.')
                    write_silence(output, start - cursor, checkpoint)
                    write_normalized(output, source, length, checkpoint)
                    cursor = start + length
                    fitted.unlink(missing_ok=True)
                else:
                    notes.append("Đoạn nằm ngoài khoảng thoại khả dụng.")
                if notes:
                    warnings[segment["id"]] = " ".join(notes)
            write_silence(output, total - cursor, checkpoint)
        checkpoint()
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
        fitted.unlink(missing_ok=True)
    return warnings
