import math
import tempfile
import wave
from pathlib import Path

from .elastic_timing import ElasticTimeline
from .speech_timing import (RATE, MAX_FIT_SPEED, MAX_TAIL_GAP, TIMING_TOLERANCE,
                            add_slot_finding, build_plan, measure_audio, record_rendered_slot, refresh_report)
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


class AlignmentNeedsReview(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__('Lời đọc cần được kiểm tra thời gian trước khi căn hoặc xuất.')


class AlignmentResult(dict):
    def __init__(self, report):
        # Legacy callers still receive gap/overlap messages. The structured
        # receipt is authoritative for severity and publishing decisions.
        super().__init__((identity, ' '.join(finding['message'] for finding in receipt['findings']
                                            if finding['severity'] != 'info' or finding['code'] == 'timing_gap_used'))
                         for identity, receipt in report['quality'].items()
                         if any(finding['severity'] != 'info' or finding['code'] == 'timing_gap_used'
                                for finding in receipt['findings']))
        self.report = report


def align(segments: list[dict], duration: float, destination: Path, retime, checkpoint, *,
          fit_speech_to_cues: bool = False, options=None, elastic=False) -> AlignmentResult:
    """Measure and render complete WAVs, publishing only a verified full plan."""
    destination = Path(destination)
    measurements = {}
    for segment in segments:
        checkpoint()
        try:
            measured = measure_audio(segment['audio_path'], segment.get('audio_key'))
            saved = segment.get('audio_measurement')
            if isinstance(saved, dict) and any(saved.get(field) != measured[field]
                                               for field in ('frames', 'rate', 'audio_key', 'fingerprint')):
                measurements[segment['id']] = dict(code='audio_stale', actual=measured)
            else:
                measurements[segment['id']] = measured
        except (OSError, KeyError, TypeError, ValueError, wave.Error, EOFError) as error:
            measurements[segment['id']] = dict(code='audio_invalid', error=str(error))
    report = build_plan(segments, duration, measurements, options=options, fit_speech_to_cues=fit_speech_to_cues)
    stretchable = {'timing_overflow', 'timing_collision'}
    errors = {finding['code'] for finding in report['findings'] if finding['severity'] == 'error'}
    if report['summary']['pending'] or errors and (not elastic or not errors <= stretchable):
        raise AlignmentNeedsReview(report)
    by_id = {row['id']: row for row in segments}
    with tempfile.TemporaryDirectory(prefix='.alignment-', dir=destination.parent) as directory:
        directory = Path(directory)
        sources, extensions = {}, []
        for index, slot in enumerate(report['slots']):
            checkpoint()
            source = Path(by_id[slot['id']]['audio_path'])
            measurement = slot['measurement']
            if slot['speed'] > 1:
                fitted = directory / f'{index}.wav'
                retime(source, fitted, slot['speed'])
                try:
                    measurement = measure_audio(fitted, measurement['audio_key'])
                    # atempo output length is not exact. A bounded second fit
                    # can absorb rounding; it always starts from the full WAV.
                    if (measurement['frames'] > slot['capacity_frames']
                            and slot['speed'] < MAX_FIT_SPEED):
                        speed = min(MAX_FIT_SPEED, slot['speed'] *
                                    (measurement['frames'] + TIMING_TOLERANCE) / slot['capacity_frames'])
                        retry = directory / f'{index}-retry.wav'
                        retime(source, retry, speed)
                        measurement = measure_audio(retry, measurement['audio_key'])
                        fitted, slot['speed'] = retry, speed
                    source = fitted
                except (OSError, ValueError, wave.Error, EOFError) as error:
                    add_slot_finding(report, slot, 'audio_invalid', 'error', f'Audio sau căn không hợp lệ: {error}',
                                     'regenerate_audio', phase='aligned')
                    continue
            record_rendered_slot(report, slot, measurement)
            if elastic:
                for identity in slot['segment_ids']:
                    quality = report['quality'][identity]
                    quality['findings'] = [finding for finding in quality['findings'] if finding['code'] not in stretchable]
            if measurement['frames'] > slot['capacity_frames']:
                metrics = dict(slot['metrics'], rendered_frames=measurement['frames'],
                               missing_frames=measurement['frames'] - slot['capacity_frames'])
                if elastic:
                    start, capacity = slot['start_frame'], slot['capacity_frames']
                    added = metrics['missing_frames']
                    extensions.append((start, start + capacity, added))
                    slot['capacity_frames'] += added
                    slot['metrics'].update(capacity_frames=capacity + added, stretch_seconds=added / RATE)
                    record_rendered_slot(report, slot, measurement)
                    add_slot_finding(report, slot, 'timing_stretched', 'info',
                                     f'Hình được co giãn thêm {added / RATE:.3f} giây để giữ đủ lời đọc.',
                                     'listen_audio', phase='aligned')
                else:
                    add_slot_finding(report, slot, 'timing_overflow', 'error',
                                     'Audio thực tế sau căn vẫn vượt khung; không cắt lời đọc.',
                                     'review_spoken_text', phase='aligned', metrics=metrics)
                    if slot['start_frame'] + measurement['frames'] > min(report['duration_frames'], slot['next_start_frame']):
                        add_slot_finding(report, slot, 'timing_collision', 'error',
                                         'Audio thực tế sẽ đè đoạn kế tiếp hoặc vượt cuối video.',
                                         'review_source_boundaries', phase='aligned', metrics=metrics)
            sources[slot['id']] = source
        refresh_report(report)
        if report['summary']['blocked']:
            raise AlignmentNeedsReview(report)
        timeline = ElasticTimeline(report['duration_frames'], extensions)
        if extensions:
            report['elastic_spans'] = timeline.spans
        temporary = directory / 'dubbed.wav'
        cursor = 0
        with wave.open(str(temporary), 'wb') as output:
            output.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            for slot in report['slots']:
                checkpoint()
                start = timeline.at(slot['start_frame'])
                write_silence(output, start - cursor, checkpoint)
                write_normalized(output, sources[slot['id']], slot['rendered_frames'], checkpoint)
                cursor = start + slot['rendered_frames']
            write_silence(output, timeline.output_frames - cursor, checkpoint)
        report['output_measurement'] = measure_audio(temporary)
        if report['output_measurement']['frames'] != timeline.output_frames:
            raise ValueError('Audio đồng bộ không đủ thời lượng video.')
        checkpoint()
        temporary.replace(destination)
    return AlignmentResult(report)
