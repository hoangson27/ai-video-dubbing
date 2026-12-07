"""Frame-based speech planning and portable, read-only timing receipts."""
import copy
import hashlib
import json
import math
import struct
import wave
from collections import OrderedDict
from pathlib import Path

from . import perf_trace, projection_reuse

RATE = 48_000
MAX_FIT_SPEED = 1.30
MAX_TAIL_GAP = .75
MAX_START_SHIFT = .35
MAX_EXTENDED_SHIFT = .75
TIMING_TOLERANCE = round(RATE * .02)
TIMING_VERSION = 'speech-timing-v1'
_MEASUREMENT_CACHE = OrderedDict()


def _key(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


@perf_trace.timed("audio.measurement")
def measure_audio(path, audio_key=None):
    """Validate the entire PCM stream and fingerprint audio independently of its path."""
    path = Path(path)
    stat = path.stat()
    identity = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev)
    cached = _MEASUREMENT_CACHE.get(identity)
    if cached is not None:
        perf_trace.count("audio.measurement_hit")
        _MEASUREMENT_CACHE.move_to_end(identity)
        return dict(cached, audio_key=audio_key)
    perf_trace.count("audio.measurement_miss")
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        header = stream.read(12)
        if len(header) != 12 or header[:4] != b'RIFF' or header[8:] != b'WAVE' or int.from_bytes(header[4:8], 'little') + 8 != stat.st_size:
            raise ValueError('WAV có header hoặc kích thước không hợp lệ.')
        while stream.tell() < stat.st_size:
            chunk = stream.read(8)
            if len(chunk) != 8:
                raise ValueError('WAV thiếu header chunk.')
            size = int.from_bytes(chunk[4:8], 'little')
            next_chunk = stream.tell() + size + (size & 1)
            if next_chunk > stat.st_size or (chunk[:4] == b'data' and size % 2):
                raise ValueError('WAV thiếu hoặc lệch frame PCM.')
            if chunk[:4] == b'fmt ' and (size < 16 or stream.read(16) != struct.pack('<HHIIHH', 1, 1, RATE, RATE * 2, 2, 16)):
                raise ValueError(f'WAV phải là PCM mono 16-bit, {RATE} Hz.')
            stream.seek(next_chunk)
        stream.seek(0)
        with wave.open(stream, 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
                raise ValueError(f'WAV phải là PCM mono 16-bit, {RATE} Hz.')
            frames = wav.getnframes()
            if frames <= 0:
                raise ValueError('WAV không có audio.')
            remaining = frames
            while remaining:
                chunk = wav.readframes(min(16_384, remaining))
                if not chunk or len(chunk) % 2:
                    raise ValueError('WAV thiếu dữ liệu PCM.')
                remaining -= len(chunk) // 2
                checksum.update(chunk)
    after = path.stat()
    if (after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino, after.st_dev) != identity[1:]:
        raise ValueError('WAV đã đổi trong khi đo; hãy kiểm tra lại.')
    result = dict(frames=frames, rate=RATE, audio_key=audio_key, fingerprint=checksum.hexdigest())
    _MEASUREMENT_CACHE[identity] = dict(result)
    while len(_MEASUREMENT_CACHE) > 4096:
        _MEASUREMENT_CACHE.popitem(last=False)
    return result


def _speech_identity(segment):
    # The inputs are sufficient to invalidate prepared speech without rerunning
    # the normalizer or reading any files while listing projects.
    fields = ('id', 'segment_ids', 'start', 'end', 'text', 'translation', 'translation_stale',
              'spoken_text', 'spoken_text_version', 'speech_override', 'audio_key', 'audio_manual',
              'manual_take_revision', 'manual_take_pending', 'voice_used', 'voice_gender', 'voice_gender_override')
    identity = {name: segment[name] for name in fields if name in segment}
    override = identity.get('speech_override')
    if isinstance(override, dict):
        identity['speech_override'] = {field: override.get(field) for field in ('text', 'status', 'input_key', 'context_key')}
    return identity


def _timing_options(options):
    fields = ('voice', 'voice_mode', 'male_voice', 'female_voice', 'speed', 'pronunciations',
              'text_profile', 'target_language', 'fit_speech_to_cues')
    speech_options = {field: options[field] for field in fields if field in options}
    speech_options['fit_speech_to_cues'] = bool(options.get('fit_speech_to_cues'))
    return speech_options


def timing_dependency(segment, next_segment, duration, options=None):
    return _key(TIMING_VERSION, _speech_identity(segment),
                _speech_identity(next_segment) if next_segment else None, duration, _timing_options(options or {}))


def _valid_measurement(value):
    return (isinstance(value, dict) and type(value.get('frames')) is int and value['frames'] > 0
            and value.get('rate') == RATE and isinstance(value.get('fingerprint'), str)
            and bool(value['fingerprint']))


def _finding(code, severity, phase, ids, message, action, metrics):
    return dict(code=code, severity=severity, phase=phase,
                blocks=['align', 'mux', 'export'] if severity == 'error' else [],
                segment_ids=list(ids), message=message, action=action, metrics=dict(metrics),
                key=_key(TIMING_VERSION, code, phase, ids, metrics))


def _seconds_metrics(metrics):
    capacity = metrics['capacity_frames']
    metrics.update(audio_seconds=metrics['audio_frames'] / RATE,
                   source_seconds=max(0, metrics['source_end_frames'] - metrics['source_start_frames']) / RATE,
                   available_seconds=capacity / RATE,
                   required_speed=metrics['audio_frames'] / capacity if capacity else None,
                   shortage_seconds=metrics['missing_frames'] / RATE,
                   used_gap_seconds=metrics['used_gap_frames'] / RATE)
    if 'start_shift_frames' in metrics:
        metrics['start_shift_seconds'] = metrics['start_shift_frames'] / RATE
    if 'rendered_frames' in metrics:
        metrics['rendered_seconds'] = metrics['rendered_frames'] / RATE
    return metrics


def record_rendered_slot(report, slot, measurement):
    """Replace predicted timing metrics with measured, complete fitted audio."""
    frames = measurement['frames']
    metrics = slot['metrics']
    metrics.update(rendered_frames=frames, speed=slot['speed'], rendered_fingerprint=measurement['fingerprint'],
                   missing_frames=max(0, frames - slot['capacity_frames']),
                   used_gap_frames=max(0, min(frames, slot['capacity_frames']) - metrics['original_frames']))
    _seconds_metrics(metrics)
    slot.update(rendered_frames=frames, rendered_measurement=measurement)
    seen = set()
    for identity in slot['segment_ids']:
        receipt = report['quality'][identity]
        receipt['metrics'].update(metrics)
        for finding in receipt['findings']:
            if id(finding) in seen:
                continue
            seen.add(id(finding))
            finding.update(phase='aligned', metrics=dict(metrics))
            if finding['code'] == 'timing_speed_adjusted':
                finding['message'] = f"Lời đọc được tăng tốc {slot['speed']:.3f}×."
            elif finding['code'] == 'timing_gap_used':
                finding['message'] = f"Lời đọc dùng thêm {metrics['used_gap_seconds']:.3f} giây khoảng nghỉ sau đoạn."
            elif finding['code'] == 'timing_grouped':
                finding['message'] = f"Đã căn liền {len(slot['segment_ids'])} đoạn."
            finding['key'] = _key(TIMING_VERSION, finding['code'], 'aligned', finding['segment_ids'], metrics)


def add_slot_finding(report, slot, code, severity, message, action, *, phase='measured', metrics=None):
    finding = _finding(code, severity, phase, slot['segment_ids'], message, action, metrics or slot['metrics'])
    for identity in slot['segment_ids']:
        report['quality'][identity]['findings'].append(finding)
    return finding


def refresh_report(report):
    """Recount distinct cues after planning, rendering, or receipt projection."""
    summary = dict(total=len(report['quality']), measured=0, ready=0, adjusted=0, blocked=0, review=0, pending=0)
    findings = {}
    for receipt in report['quality'].values():
        current = receipt['findings']
        blocked = any(item['severity'] == 'error' for item in current)
        adjusted = any(item['code'] in ('timing_gap_used', 'timing_speed_adjusted', 'timing_grouped', 'timing_shifted', 'timing_stretched')
                       for item in current)
        pending = receipt['status'] in ('pending', 'stale')
        if not pending:
            receipt['status'] = 'blocked' if blocked else 'adjusted' if adjusted else 'ready'
        summary['measured'] += bool(receipt['metrics'].get('measured'))
        summary['pending'] += pending
        summary['blocked'] += blocked and not pending
        summary['review'] += not pending and any(item['severity'] == 'warning' for item in current)
        summary['ready'] += not pending and not blocked
        summary['adjusted'] += not pending and not blocked and adjusted
        for finding in current:
            findings[finding['key']] = finding
    report.update(summary=summary, findings=list(findings.values()))
    report['key'] = _key(TIMING_VERSION, [(identity, value['key'], value['status'],
                                        [item['key'] for item in value['findings']])
                                       for identity, value in report['quality'].items()])
    return report


def _schedule_starts(ordered, measurements, total, max_shift):
    """Use adjacent gaps within a bounded shift, keeping fixed anchors for uncertain cues."""
    starts = [round(row['start'] * RATE) for row in ordered]
    ends = [round(row['end'] * RATE) for row in ordered]
    shift = round(max_shift * RATE)
    tail = round(MAX_TAIL_GAP * RATE)
    lengths, earliest, latest = [], [], []
    previous_end = 0
    for i, row in enumerate(ordered):
        start, end = starts[i], ends[i]
        measured = measurements.get(row['id'])
        next_start = starts[i + 1] if i + 1 < len(starts) else total
        overlap = start < previous_end or next_start < end
        previous_end = max(previous_end, end)
        if (_valid_measurement(measured) and measured.get('audio_key') == row.get('audio_key')
                and 0 <= start < end <= total and not overlap):
            minimum = math.ceil(measured['frames'] / MAX_FIT_SPEED) + TIMING_TOLERANCE
            allowed = 0 if row.get('audio_manual') else shift
            first = max(0, start - allowed)
            last = min(start + allowed, min(total, end + tail) - minimum)
            if last >= first:
                earliest.append(first)
                latest.append(last)
                lengths.append(minimum)
                continue
        earliest.append(start)
        latest.append(start)
        lengths.append(0)
    for i in range(len(starts) - 2, -1, -1):
        bound = min(latest[i], latest[i + 1] - lengths[i])
        if bound >= earliest[i]:
            latest[i] = bound
        else:
            earliest[i] = latest[i] = starts[i]
            lengths[i] = 0  # Leave the blocker visible while scheduling the following cues.
    scheduled, cursor = [], 0
    for start, first, last, minimum in zip(starts, earliest, latest, lengths):
        placed = max(min(start, last), first, cursor) if minimum and cursor <= last else start
        scheduled.append(placed)
        cursor = placed + minimum if minimum and cursor <= last else placed
    # A locked cue is never moved; use the original plan on an inconsistent schedule.
    return scheduled if all(a <= b for a, b in zip(scheduled, scheduled[1:])) else starts


@perf_trace.timed("align.full_plan")
def build_plan(segments, duration, measurements, *, options=None, fit_speech_to_cues=False):
    """Plan complete input WAVs; no filesystem, speech preparation or model work."""
    total = round(duration * RATE)
    if total <= 0 or 2 * total >= 2 ** 32 - 44:
        raise ValueError('Thời lượng vượt giới hạn của WAV PCM 48 kHz.')
    options = dict(options or {})
    options['fit_speech_to_cues'] = bool(fit_speech_to_cues or options.get('fit_speech_to_cues'))
    ordered = sorted(segments, key=lambda row: (row['start'], row['end']))
    starts = [round(row['start'] * RATE) for row in ordered]
    report = _build_plan(ordered, starts, total, duration, measurements, options)
    if options.get('auto_resolve_warnings') and options['fit_speech_to_cues']:
        baseline = blocked_cues(report)
        remaining = baseline
        for limit in (MAX_START_SHIFT, MAX_EXTENDED_SHIFT):
            if not remaining:
                break
            schedule = _schedule_starts(ordered, measurements, total, limit)
            if schedule == starts:
                continue
            candidate = _build_plan(ordered, schedule, total, duration, measurements, options)
            candidate_blocked = blocked_cues(candidate)
            if candidate_blocked <= baseline and len(candidate_blocked) < len(remaining):
                report, starts, remaining = candidate, schedule, candidate_blocked
    return report


def blocked_cues(report):
    return {identity for identity, quality in report['quality'].items() if quality['status'] == 'blocked'}


def _build_plan(ordered, starts, total, duration, measurements, options):
    report = dict(version=TIMING_VERSION, quality={}, slots=[], duration_frames=total)
    for index, segment in enumerate(ordered):
        following = ordered[index + 1] if index + 1 < len(ordered) else None
        ids = list(dict.fromkeys(segment.get('segment_ids') or [segment['id']]))
        source_start, end = round(segment['start'] * RATE), round(segment['end'] * RATE)
        start = starts[index]
        next_start = starts[index + 1] if following else total
        source_next = round(following['start'] * RATE) if following else total
        original = max(0, min(total, next_start, end) - start)
        capacity = max(0, min(total, next_start, end + round(MAX_TAIL_GAP * RATE)) - start)
        measurement = measurements.get(segment['id'])
        measured = _valid_measurement(measurement)
        frames = measurement['frames'] if measured else 0
        speed = min(MAX_FIT_SPEED, max(1., frames / capacity)) if capacity else 1.
        predicted = math.ceil(frames / speed - 1e-9)
        metrics = dict(measured=measured, source_start_frames=source_start, source_end_frames=end,
                       original_frames=original, capacity_frames=capacity, audio_frames=frames,
                       predicted_frames=predicted, speed=speed, missing_frames=max(0, predicted - capacity),
                       used_gap_frames=max(0, min(predicted, capacity) - original), rate=RATE,
                       start_shift_frames=start - source_start)
        _seconds_metrics(metrics)
        dependency = timing_dependency(segment, following, duration, options)
        if start != source_start or next_start != source_next:
            dependency = _key(dependency, 'scheduled-v1', start, next_start)
        receipt_key = _key(dependency, measurement)
        for identity in ids:
            report['quality'][identity] = dict(version=TIMING_VERSION, key=receipt_key,
                                              dependency_key=dependency, status='ready' if measured else 'pending',
                                              findings=[], metrics=dict(metrics))
        slot = dict(id=segment['id'], segment_ids=ids, start_frame=start, end_frame=end,
                    next_start_frame=next_start, capacity_frames=capacity, speed=speed,
                    predicted_frames=predicted, audio_frames=frames, measurement=copy.deepcopy(measurement), metrics=metrics)
        report['slots'].append(slot)
        if following and source_next < end:
            add_slot_finding(report, slot, 'source_overlap', 'warning', 'Mốc nguồn trùng thời gian với đoạn kế tiếp.',
                             'review_source_boundaries')
        invalid_slot = start < 0 or start >= total or end <= start or capacity <= 0
        if invalid_slot:
            add_slot_finding(report, slot, 'timing_no_slot', 'error', 'Đoạn không có khung thoại khả dụng trong video.',
                             'review_source_boundaries')
        if measurement is None:
            text = segment.get('translation') or ''
            estimated = len(text.split()) / 4.5
            if estimated * RATE > original:
                add_slot_finding(report, slot, 'timing_estimate', 'info',
                                 'Ước lượng lời đọc có thể dài hơn mốc nguồn; cần đo audio.', 'generate_audio',
                                 phase='estimate', metrics={'estimated_seconds': estimated, 'slot_seconds': original / RATE})
            continue
        if not measured:
            for identity in ids:
                report['quality'][identity]['status'] = 'blocked'
            code = measurement.get('code', 'audio_invalid') if isinstance(measurement, dict) else 'audio_invalid'
            add_slot_finding(report, slot, code, 'error', 'Audio thiếu, hỏng hoặc không còn khớp dữ liệu đã đo.', 'regenerate_audio')
            continue
        if measurement.get('audio_key') != segment.get('audio_key'):
            add_slot_finding(report, slot, 'audio_stale', 'error', 'Audio đã đo thuộc lời đọc hoặc giọng cũ.', 'regenerate_audio')
        if invalid_slot:
            continue
        if predicted > capacity:
            add_slot_finding(report, slot, 'timing_overflow', 'error',
                             'Lời đọc vẫn vượt khung sau các điều chỉnh cho phép; audio được giữ đủ.',
                             'review_source_boundaries' if source_next < end else 'review_spoken_text')
            if start + predicted > min(total, next_start):
                add_slot_finding(report, slot, 'timing_collision', 'error',
                                 'Audio sẽ đè đoạn kế tiếp hoặc vượt cuối video.', 'review_source_boundaries')
        if speed > 1:
            add_slot_finding(report, slot, 'timing_speed_adjusted', 'info', f'Dự kiến tăng tốc lời đọc {speed:.3f}×.', 'listen_audio')
        if start != source_start:
            add_slot_finding(report, slot, 'timing_shifted', 'info',
                             f"Lời đọc dịch mốc {abs(metrics['start_shift_seconds']):.3f} giây để dùng khoảng trống.",
                             'listen_audio')
        if metrics['used_gap_frames']:
            add_slot_finding(report, slot, 'timing_gap_used', 'info',
                             f"Dự kiến dùng thêm {metrics['used_gap_frames'] / RATE:.3f} giây khoảng nghỉ sau đoạn.", 'listen_audio')
        if len(ids) > 1:
            add_slot_finding(report, slot, 'timing_grouped', 'info', f'Đã chuẩn bị lời đọc nhóm {len(ids)} đoạn; chờ căn vào video.', 'listen_audio')
    return refresh_report(report)


def _preview_plan(job, segments, duration, measurements):
    options = job.get('options') or {}
    scope = projection_reuse.current(job.get('id'))
    perf_trace.count('align.preview_plan_request')
    if scope is None or not scope.plans or len(segments) > projection_reuse.MAX_PLAN_CUES:
        return build_plan(segments, duration, measurements, options=options)
    with perf_trace.span('align.preview_plan_key'):
        # Keep value types in the in-memory key, including tuple versus list.
        key = repr((TIMING_VERSION, duration, _timing_options(options), bool(options.get('auto_resolve_warnings')),
                    [(_speech_identity(row), measurements.get(row['id'])) for row in segments]))
    if key == scope.plan_key:
        perf_trace.count('align.preview_plan_hit')
        with perf_trace.span('align.preview_plan_copy'):
            return json.loads(scope.plan_result)
    perf_trace.count('align.preview_plan_miss')
    result = build_plan(segments, duration, measurements, options=options)
    with perf_trace.span('align.preview_plan_copy'):
        try:
            snapshot = json.dumps(result, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            portable = json.loads(snapshot) == result
        except (TypeError, ValueError):
            portable = False
    if portable:
        scope.plan_result = snapshot
        scope.plan_key = key
        perf_trace.maximum('align.preview_plan_entries_peak', 1)
        perf_trace.maximum('align.preview_plan_cues_peak', len(segments))
        perf_trace.maximum('align.preview_plan_chars_peak', len(snapshot))
    return result


def assess_project_timing(job):
    """Project persisted evidence only. Never probe paths or run speech preparation."""
    segments = job.get('segments', [])
    duration = (job.get('metadata') or {}).get('duration', job.get('duration'))
    if not duration:
        duration = max([row.get('end', 0) for row in segments] + [1 / RATE])
    report = _preview_plan(job, segments, duration,
                           {row['id']: row.get('audio_measurement_error') or row.get('audio_measurement') for row in segments})
    for segment in segments:
        identity = segment['id']
        expected = report['quality'][identity]
        saved = segment.get('timing_quality')
        if isinstance(saved, dict) and (saved.get('version') == TIMING_VERSION
                                      and saved.get('dependency_key') == expected['dependency_key']
                                      and saved.get('key') == expected['key']):
            report['quality'][identity] = copy.deepcopy(saved)
        elif saved:
            expected.update(status='stale', findings=[])
        elif expected['status'] != 'blocked':
            expected.update(status='pending', findings=[finding for finding in expected['findings']
                                                       if finding['phase'] == 'estimate'])
    return refresh_report(report)
