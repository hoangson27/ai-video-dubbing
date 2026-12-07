"""Timing receipts, bounded speech groups and publication gates."""
import copy
import uuid
import wave
from pathlib import Path

from . import perf_trace, providers
from .jobs import digest, read_json, write_json
from .voice_options import selected_voice


def alignment_input_key(job):
    from .spoken import spoken_input
    options = job.get('options', {})
    rows = []
    for row in job.get('segments', []):
        try:
            spoken = spoken_input(row, options)
        except ValueError:
            spoken = None
        rows.append([row['id'], row['start'], row['end'], spoken, row.get('audio_path'),
                     row.get('audio_key'), row.get('audio_measurement'), row.get('audio_measurement_error'), selected_voice(row, options)])
    version = 'alignment-input-elastic-v1' if options.get('elastic_timing') else 'alignment-input-v1'
    return digest(version, rows, (job.get('metadata') or {}).get('duration'),
                  options.get('speed'), options.get('fit_speech_to_cues', False))


def apply_timing_report(job, report):
    qualities = report.get('quality', {})
    messages = []
    for row in job.get('segments', []):
        quality = qualities.get(row['id'])
        if quality is None:
            continue
        row['timing_quality'] = copy.deepcopy(quality)
        if row.get('warning') and not row.get('alignment_warning_history'):
            row['alignment_warning_history'] = row['warning']
        notes = [finding['message'] for finding in quality.get('findings', [])
                 if finding['severity'] in ('error', 'warning')]
        row['warning'] = ' '.join(dict.fromkeys(notes)) or None
        messages.extend(f"Đoạn {row['id']}: {note}" for note in dict.fromkeys(notes))
    job['timing_quality_summary'] = copy.deepcopy(report['summary'])
    job['warnings'] = messages


def project_timing_view(job):
    """Project current receipts without opening audio or changing disk state."""
    from .speech_edits import refresh_speech_edits
    from .speech_timing import assess_project_timing
    refresh_speech_edits(job)
    rows = job.get('segments', [])
    for row in rows:
        if not row.get('audio_path'):
            for field in ('audio_measurement', 'audio_measurement_error', 'audio_duration_frames'):
                row.pop(field, None)
    legacy = [row for row in rows if not row.get('timing_quality') and (row.get('warning') or row.get('duration_warning'))]
    if any(not isinstance(row.get('id'), str) or not all(isinstance(row.get(field), (int, float))
           for field in ('start', 'end')) for row in rows):
        job['timing_quality_summary'] = dict(total=len(rows), measured=0, ready=0, adjusted=0,
                                            blocked=0, review=len(legacy), pending=len(rows))
        return job
    report = assess_project_timing(job)
    legacy_ids = {id(row) for row in legacy}
    for row in rows:
        if id(row) in legacy_ids:
            continue  # Historical strings stay visible until explicit checking.
        if row['id'] in report.get('quality', {}):
            row['timing_quality'] = report['quality'][row['id']]
    job['timing_quality_summary'] = report['summary']
    job['timing_quality_summary']['review'] += len(legacy)
    if job.get('speech_groups'):
        from .speech_groups import group_context_key
        ordered = sorted(job['segments'], key=lambda row: (row['start'], row['end']))
        by_id = {row['id']: row for row in ordered}
        positions = {row['id']: index for index, row in enumerate(ordered)}
        for group in job['speech_groups']:
            ids = group.get('segment_ids', [])
            if not ids or any(identity not in by_id for identity in ids):
                group['selected'] = False
                continue
            end_index = positions[ids[-1]] + 1
            following = ordered[end_index] if end_index < len(ordered) else None
            key = group_context_key([by_id[identity] for identity in ids], job['options'],
                                    (job.get('metadata') or {}).get('duration'), following)
            group['selected'] = bool(group.get('selected') and group.get('context_key') == key)
    return job


class TimingWorkflow:
    @staticmethod
    @perf_trace.timed("tts.cache_validation")
    def audio_cache_valid(path, key):
        from .speech_timing import measure_audio
        path = Path(path)
        try:
            receipt = read_json(path.with_suffix('.receipt.json'))
            return (receipt.get('version') == 'tts-cache-v1' and receipt.get('key') == key
                    and receipt.get('measurement') == measure_audio(path, key))
        except (OSError, ValueError, TypeError, AttributeError, wave.Error, EOFError):
            return False

    @staticmethod
    def record_audio_cache(path, key):
        from .speech_timing import measure_audio
        path = Path(path)
        write_json(path.with_suffix('.receipt.json'),
                   {'version': 'tts-cache-v1', 'key': key, 'measurement': measure_audio(path, key)})

    @staticmethod
    def measure_segment_audio(row):
        from .speech_timing import measure_audio
        measurement = measure_audio(Path(row['audio_path']), row.get('audio_key'))
        row.update(audio_measurement=measurement, audio_duration_frames=measurement['frames'])
        row.pop('audio_measurement_error', None)
        return measurement

    def alignment_current(self, job, *, verify_files=False):
        from .speech_timing import TIMING_VERSION, measure_audio
        receipt = job.get('alignment_receipt')
        if not isinstance(receipt, dict) or receipt.get('input_key') != alignment_input_key(job):
            return False
        report = receipt.get('report', {})
        if (report.get('version') != TIMING_VERSION or report.get('summary', {}).get('blocked')
                or report.get('summary', {}).get('pending') or not receipt.get('units')):
            return False
        if report.get('elastic_spans'):
            from .elastic_timing import alignment_timeline
            try:
                timeline = alignment_timeline(report, job['metadata']['duration'])
                if (receipt.get('dubbed_measurement') or {}).get('frames') != timeline.output_frames:
                    return False
            except (ValueError, TypeError, KeyError):
                return False
        expected_ids = [row['id'] for row in job.get('segments', [])]
        covered = [identity for unit in receipt['units'] for identity in unit.get('segment_ids', [unit['id']])]
        if len(covered) != len(set(covered)) or set(covered) != set(expected_ids):
            return False
        if not verify_files:
            return True
        sources = [(unit.get('audio_path'), unit.get('audio_measurement'), unit.get('audio_key'))
                   for unit in receipt['units']]
        sources.append((job.get('artifacts', {}).get('dubbed'), receipt.get('dubbed_measurement'), None))
        try:
            for path, saved, audio_key in sources:
                self.checkpoint()
                if not path or not saved or measure_audio(Path(path), audio_key) != saved:
                    return False
        except (OSError, ValueError, wave.Error, EOFError):
            return False
        return True

    def preflight_timing(self, job):
        if not self.alignment_current(job, verify_files=True):
            raise ValueError('Cần kiểm tra và đồng bộ thời gian lời đọc trước khi xuất bản mới. Bản cũ được giữ để đối chiếu.')

    def prepare_speech_groups(self, job, base_report):
        from .alignment import frame_count
        from .speech_groups import VERSION, eligible_groups, group_context_key
        from .speech_timing import build_plan, measure_audio
        from .spoken import spoken_input
        blocked = {identity for identity, quality in base_report['quality'].items()
                   if quality.get('status') == 'blocked'}
        invalid = {identity for identity, quality in base_report['quality'].items()
                   if any(issue['code'] in ('audio_stale', 'audio_invalid') for issue in quality.get('findings', []))}
        candidates = eligible_groups(job['segments'], job['options'], blocked)
        candidates = [members for members in candidates if not any(row['id'] in invalid for row in members)]
        previous = {group['key']: dict(group, selected=False) for group in job.get('speech_groups', [])}
        groups, selected = [], {}
        speech = None
        signature = self.tts_key()
        directory = self.jobs.directory(job['id']) / '05-voice'
        ordered = sorted(job['segments'], key=lambda row: (row['start'], row['end']))
        positions = {row['id']: index for index, row in enumerate(ordered)}
        for members in candidates:
            self.checkpoint()
            ids = [row['id'] for row in members]
            voice = selected_voice(members[0], job['options'])
            text = ' '.join(spoken_input(row, job['options']) for row in members)
            key = digest(VERSION, signature, ids, text, voice, job['options']['speed'])
            group = copy.deepcopy(previous.get(key, {}))
            output = Path(group['audio_path']) if group.get('audio_path') else directory / f'group-{key[:24]}.wav'
            saved_measurement = group.get('audio_measurement')
            stale_cache = False
            measurement = None
            try:
                actual = measure_audio(output, key)
                if saved_measurement is not None and actual == saved_measurement:
                    measurement = actual
                else:
                    stale_cache = True
            except (OSError, ValueError, wave.Error, EOFError):
                stale_cache = bool(group)
            if stale_cache:
                job.setdefault('speech_group_history', []).append(dict(group, audio_path=str(output), stale=True))
                output = directory / f'group-{key[:24]}-{uuid.uuid4().hex[:12]}.wav'
            group.update(key=key, segment_ids=ids, text=text, voice=voice, speed=job['options']['speed'],
                         audio_path=str(output), start=members[0]['start'], end=members[-1]['end'])
            group['rebuilt_stale_cache'] = stale_cache
            if measurement is None:
                raw, part = output.with_suffix('.raw.part.wav'), output.with_suffix('.part.wav')
                try:
                    if speech is None:
                        speech = self.speech_provider(signature)
                    speech.synthesize(text, voice, raw)
                    self.checkpoint()
                    self.media.retime(raw, part, job['options']['speed'])
                    self.checkpoint()
                    if not frame_count(part):
                        raise ValueError('Giọng đọc nhóm bị trống.')
                    part.replace(output)
                    measurement = measure_audio(output, key)
                finally:
                    raw.unlink(missing_ok=True)
                    part.unlink(missing_ok=True)
            group['audio_measurement'] = measurement
            group['audio_key'] = key
            unit = dict(members[0], id=ids[0], segment_ids=ids, start=group['start'], end=group['end'],
                        audio_path=str(output), audio_key=key, audio_measurement=measurement,
                        audio_duration_frames=measurement['frames'])
            next_index = positions[ids[-1]] + 1
            next_start = ordered[next_index]['start'] if next_index < len(ordered) else job['metadata']['duration']
            group['context_key'] = group_context_key(members, job['options'], job['metadata']['duration'],
                                                     ordered[next_index] if next_index < len(ordered) else None)
            capacity = max(0., min(job['metadata']['duration'], next_start, group['end'] + .75) - group['start'])
            group['selected'] = measurement['frames'] / measurement['rate'] <= capacity * 1.3
            if group['selected']:
                selected[ids[0]] = unit
            groups.append(group)
            job['speech_groups'] = groups + [entry for entry in previous.values() if entry['key'] not in {g['key'] for g in groups}]
            self.save_event(job)
            self.boundary()
        # Keep immutable previous group audio/history, but select only units
        # recomputed for this context. Original per-cue audio is retained.
        member_ids = {identity for unit in selected.values() for identity in unit['segment_ids']}
        result = []
        for row in ordered:
            if row['id'] in selected:
                result.append(selected[row['id']])
            elif row['id'] not in member_ids:
                result.append(row)
        return result

    @perf_trace.timed("align.pass")
    def align_speech(self, job, *, elastic=False):
        from .alignment import AlignmentNeedsReview, align
        from .pipeline import Paused
        from .speech_timing import build_plan, measure_audio
        self.progress('align', 84, 'Kiểm tra thời lượng và căn lời đọc, giữ đủ nội dung.')
        measurements = {}
        for row in job['segments']:
            self.checkpoint()
            try:
                actual = measure_audio(Path(row['audio_path']), row.get('audio_key'))
                saved = row.get('audio_measurement')
                if isinstance(saved, dict) and any(saved.get(field) != actual[field]
                        for field in ('frames', 'rate', 'audio_key', 'fingerprint')):
                    measurements[row['id']] = {'code': 'audio_stale', 'actual': actual}
                    row['audio_measurement_error'] = measurements[row['id']]
                else:
                    # Legacy audio has no prior receipt to contradict. Once
                    # measured, later align/export may never replace this
                    # trusted receipt without synthesis or explicit import.
                    row.update(audio_measurement=actual, audio_duration_frames=actual['frames'])
                    row.pop('audio_measurement_error', None)
                    measurements[row['id']] = actual
            except (OSError, ValueError, wave.Error, EOFError) as error:
                measurements[row['id']] = {'code': 'audio_invalid', 'error': str(error)}
                row['audio_measurement_error'] = measurements[row['id']]
        base = build_plan(job['segments'], job['metadata']['duration'], measurements,
                          options=job['options'], fit_speech_to_cues=job['options'].get('fit_speech_to_cues', False))
        def rebase(report):
            from .speech_timing import refresh_report
            for identity, quality in report['quality'].items():
                original = base['quality'].get(identity)
                if original:
                    quality.update(key=original['key'], dependency_key=original['dependency_key'])
            return refresh_report(report)
        render_rows = job['segments']
        if job['options'].get('fit_speech_to_cues') and base['summary']['blocked']:
            grouped = self.prepare_speech_groups(job, base)
            grouped_plan = build_plan(grouped, job['metadata']['duration'],
                                      {row['id']: row.get('audio_measurement_error') or row.get('audio_measurement')
                                       for row in grouped}, options=job['options'])
            new_blockers = any(quality['status'] == 'blocked' and base['quality'][identity]['status'] != 'blocked'
                               for identity, quality in grouped_plan['quality'].items())
            if new_blockers:
                for group in job.get('speech_groups', []):
                    group['selected'] = False
            else:
                render_rows = grouped
        directory = self.jobs.directory(job['id']) / '06-aligned'
        destination = directory / f'dubbed-{uuid.uuid4().hex[:12]}.wav'
        try:
            result = align(render_rows, job['metadata']['duration'], destination, self.media.retime, self.checkpoint,
                           fit_speech_to_cues=job['options'].get('fit_speech_to_cues', False), options=job['options'],
                           elastic=elastic)
        except AlignmentNeedsReview as error:
            rebase(error.report)
            apply_timing_report(job, error.report)
            report_path = directory / f'timing-{uuid.uuid4().hex[:12]}.json'
            write_json(report_path, error.report)
            job['artifacts']['timing_report'] = str(report_path)
            job['stages']['align'].update(status='paused', reason='timing_review_required', error=None)
            job['pause_reason'] = 'timing_review_required'
            self.save_event(job)
            raise Paused('Cần xử lý thời gian lời đọc; đã giữ đủ kết quả để tiếp tục.')
        report = rebase(result.report)
        apply_timing_report(job, report)
        job['artifacts']['dubbed'] = str(destination)
        job['alignment_receipt'] = {'input_key': alignment_input_key(job), 'report': report,
            'units': [dict(id=row['id'], segment_ids=row.get('segment_ids', [row['id']]),
                           audio_path=row['audio_path'], audio_key=row.get('audio_key'),
                           audio_measurement=measure_audio(Path(row['audio_path']), row.get('audio_key')))
                      for row in render_rows], 'dubbed_measurement': measure_audio(destination)}
        job.pop('pause_reason', None)
        job['stages']['align'].pop('reason', None)
        write_json(destination.with_suffix('.json'), report)
