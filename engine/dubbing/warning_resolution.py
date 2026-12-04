"""Bounded, reversible automatic remediation of current warning evidence."""
import copy
import re
import time
import uuid
import wave
from pathlib import Path

from . import providers
from .jobs import digest, file_digest, read_json, safe_tree, write_json

VERSION = 'warning-resolution-v1'
SOURCE_CODES = {'source_asr', 'source_boundary', 'source_overlap', 'timing_no_slot'}
TEXT_CODES = {'missing_translation', 'missing_spoken_text', 'stale_translation', 'foreign_script',
              'foreign_language', 'source_echo', 'translation_generation', 'translation_review',
              'language_uncertain', 'numbers', 'confirmed_term', 'tts_empty', 'tts_dropped_text'}


def automatic_warnings(options):
    return options.get('auto_resolve_warnings', options.get('fit_speech_to_cues', False)) is True


def repair_input_key(job):
    return digest(VERSION, job.get('options'), (job.get('metadata') or {}).get('duration'),
                  [(row.get('id'), row.get('text'), row.get('start'), row.get('end'),
                    row.get('translation'), row.get('translation_stale'), row.get('speech_override'),
                    row.get('asr_warning')) for row in job.get('segments', [])], job.get('settings'))


def collect_warning_issues(job, *, check_normalizer=False):
    """Project all actionable codes, including advisory findings; no model calls."""
    from .speech_quality import assess_text
    from .speech_timing import build_plan
    from .speech_edits import refresh_speech_edits
    projected = copy.deepcopy(job)
    refresh_speech_edits(projected)
    rows = projected.get('segments', [])
    issues = {}
    for row in rows:
        quality = assess_text(row, projected.get('options', {}), check_normalizer=check_normalizer)
        entries = [(issue, 'error') for issue in quality['blockers']] + [(issue, 'warning') for issue in quality['warnings']]
        if quality['status'] == 'pending':
            entries.append(({'code': 'missing_translation', 'message': 'Chưa có bản dịch.'}, 'error'))
        for issue, severity in entries:
            key = (row['id'], issue['code'])
            issues[key] = dict(segment_id=row['id'], code=issue['code'], message=issue['message'],
                               severity=severity, blocks=['synthesize', 'align', 'mux'] if severity == 'error' else [])
    duration = (projected.get('metadata') or {}).get('duration')
    if rows and duration:
        report = build_plan(rows, duration, {row['id']: row.get('audio_measurement_error') or row.get('audio_measurement')
                                            if row.get('audio_path') else None for row in rows}, options=projected.get('options'))
        # A current selected-group/aligned receipt supersedes per-cue planning.
        from .timing_workflow import project_timing_view
        project_timing_view(projected)
        for row in projected['segments']:
            saved = row.get('timing_quality')
            quality = saved if saved and saved.get('status') not in ('pending', 'stale') else report['quality'][row['id']]
            for finding in quality.get('findings', []):
                if finding['severity'] == 'info':
                    continue
                key = (row['id'], finding['code'])
                issues[key] = dict(segment_id=row['id'], code=finding['code'], message=finding['message'],
                                   severity=finding['severity'], blocks=finding['blocks'])
    return list(issues.values())


class WarningWorkflow:
    def _warning_save(self, job):
        state = job.get('warning_resolution')
        if state and state.get('state') in ('running', 'paused'):
            state['input_key'] = repair_input_key(job)
        self.save_event(job)

    def _begin_warning_resolution(self, job, *, explicit=False):
        current = job.get('warning_resolution')
        if (not explicit and isinstance(current, dict) and current.get('input_key') == repair_input_key(job)
                and current.get('state') not in ('restored', 'failed')):
            if current['state'] == 'paused':
                current['state'] = 'running'
            return current
        identity = uuid.uuid4().hex
        directory = self.jobs.directory(job['id'])
        snapshot = directory / 'logs' / f'warning-before-{identity}.json'
        before = copy.deepcopy(job)
        for field in ('warning_resolution', 'warning_resolution_history', 'cancel_path', 'pending_output', '_segment_snapshot'):
            before.pop(field, None)
        write_json(snapshot, {'version': VERSION, 'job': self.jobs._paths(before, directory, True)})
        entry = dict(id=identity, created=time.time(), state='running', snapshot_path=str(snapshot),
                     snapshot_sha256=file_digest(snapshot))
        job.setdefault('warning_resolution_history', []).append(entry)
        issues = collect_warning_issues(job)
        state = dict(version=VERSION, id=identity, snapshot_id=identity, state='running', phase='source',
                     created=entry['created'], items=[dict(issue, status='pending', reason='Chờ xử lý.') for issue in issues],
                     summary=dict(total=len(issues), fixed=0, remaining=len(issues), attempted=0,
                                  blocked=sum(bool(issue['blocks']) for issue in issues)), attempts={})
        job['warning_resolution'] = state
        self._warning_save(job)
        return state

    def _warning_attempt(self, job, phase, identity, *, limit=1):
        state = job['warning_resolution']
        token = f'{phase}:{identity}'
        attempt = state['attempts'].setdefault(token, {'count': 0, 'reason': ''})
        if attempt['count'] >= limit:
            return None
        self.checkpoint()
        attempt['count'] += 1
        state['phase'] = phase
        self._warning_save(job)  # The bound survives cancellation and process restarts.
        return attempt

    @staticmethod
    def _control_error(error):
        from .pipeline import Cancelled, Paused
        return isinstance(error, (Cancelled, Paused))

    def _inspect_warning_audio(self, job):
        from .speech_timing import measure_audio
        for row in job.get('segments', []):
            if not row.get('audio_path'):
                continue
            try:
                actual = measure_audio(Path(row['audio_path']), row.get('audio_key'))
                saved = row.get('audio_measurement')
                if saved and saved != actual:
                    row['audio_measurement_error'] = {'code': 'audio_stale', 'actual': actual}
            except (OSError, ValueError, wave.Error, EOFError) as error:
                row['audio_measurement_error'] = {'code': 'audio_invalid', 'error': str(error)}

    def _repair_warning_inputs(self, job):
        from .source_repair import repair_source_warnings
        from .manual_audio import clear_selected_audio, manual_take_status
        from .speech_edits import refresh_speech_edits, validate_spoken_edit
        from .stages import invalidate
        state = job['warning_resolution']
        issues = collect_warning_issues(job)
        source = [issue for issue in issues if issue['code'] in SOURCE_CODES
                  and self._warning_attempt(job, 'source', f"{issue['segment_id']}:{issue['code']}")]
        if source:
            for outcome in repair_source_warnings(self, job, source):
                state.setdefault('outcomes', {})[f"{outcome['segment_id']}:{outcome['code']}"] = outcome
            self._warning_save(job)
        # One translation attempt per cue handles all its translation findings.
        ids = list(dict.fromkeys(issue['segment_id'] for issue in collect_warning_issues(job)
                                 if issue['code'] in TEXT_CODES))
        for identity in ids:
            attempt = self._warning_attempt(job, 'translation', identity)
            if not attempt:
                continue
            try:
                self.segment_action(job, {'action': 'retranslate_segment', 'segment_id': identity})
            except (ValueError, RuntimeError, OSError, providers.OllamaHTTPError) as error:
                if self._control_error(error):
                    raise
                attempt['reason'] = str(error)
            self._warning_save(job)
            self.boundary()
        refresh_speech_edits(job)
        for row in job['segments']:
            self.checkpoint()
            override = row.get('speech_override')
            if isinstance(override, dict) and override.get('status') == 'stale':
                attempt = self._warning_attempt(job, 'stale_speech', row['id'])
                if attempt:
                    try:
                        text = validate_spoken_edit(row, job['options'], override.get('text'))
                        self.apply_spoken_text(job, {'segment_id': row['id'], 'text': text})
                    except (ValueError, RuntimeError, OSError) as error:
                        if self._control_error(error):
                            raise
                        # The new authorization permits restoring speech from
                        # the current translation, with old edits recoverable.
                        self.clear_spoken_text(job, {'segment_id': row['id']})
                        attempt['reason'] = f'Đã giữ lời riêng cũ trong lịch sử và dùng bản dịch hiện tại: {error}'
            if manual_take_status(row, job['options']) in ('unconfirmed', 'invalid') or (
                    row.get('audio_manual') and row.get('audio_measurement_error')):
                clear_selected_audio(row, require_confirmation=False)
                invalidate(job, 'synthesize')
        self._warning_save(job)

    def prepare_warning_inputs(self, job):
        """Automatic pipeline hook before TTS; never used by read operations."""
        if getattr(self, '_warning_active', False) or not automatic_warnings(job.get('options', {})):
            return
        issues = collect_warning_issues(job)
        if not issues:
            return
        state = self._begin_warning_resolution(job)
        if state['state'] in ('completed', 'needs_review'):
            return
        self._warning_active = True
        try:
            self._repair_warning_inputs(job)
        except Exception as error:
            state['state'] = 'paused' if self._control_error(error) else 'failed'
            self._warning_save(job)
            raise
        finally:
            self._warning_active = False

    def _warning_finalize(self, job, error=None):
        state = job['warning_resolution']
        current = {(issue['segment_id'], issue['code']): issue for issue in collect_warning_issues(job, check_normalizer=True)}
        items = {(item['segment_id'], item['code']): item for item in state['items']}
        for key, issue in current.items():
            items.setdefault(key, dict(issue))
        for key, item in items.items():
            issue = current.get(key)
            item.update(status='unresolved' if issue else 'fixed')
            if issue:
                outcome = state.get('outcomes', {}).get(f'{key[0]}:{key[1]}', {})
                attempt = state['attempts'].get(f'translation:{key[0]}', {})
                shortening = state['attempts'].get(f'shorten:{key[0]}', {})
                item.update(issue, reason=outcome.get('reason') or shortening.get('reason') or attempt.get('reason')
                            or issue['message'])
            else:
                item['reason'] = 'Kiểm tra lại không còn phát hiện vấn đề này.'
        state['items'] = list(items.values())
        remaining = sum(item['status'] == 'unresolved' for item in items.values())
        blocked = sum(bool(issue['blocks']) for issue in current.values())
        state.update(state='needs_review' if remaining or error else 'completed', phase='finished', finished=time.time(),
                     summary=dict(total=len(items), fixed=len(items) - remaining, remaining=remaining,
                                  attempted=sum(attempt['count'] for attempt in state['attempts'].values()), blocked=blocked))
        if error:
            state['error'] = str(error)
        entry = next(row for row in job['warning_resolution_history'] if row['id'] == state['id'])
        entry.update(state=state['state'], summary=copy.deepcopy(state['summary']), finished=state['finished'])
        state['input_key'] = repair_input_key(job)
        self._warning_save(job)

    def resolve_warnings(self, job, request):
        from .pipeline import Paused
        from .speech_edits import refresh_speech_edits
        if not automatic_warnings(job.get('options', {})):
            raise ValueError('Hãy bật Xử lý tự động cảnh báo trước khi chạy.')
        if not job.get('segments') or not job.get('metadata'):
            raise ValueError('Cần có lời nguồn và thông tin video trước khi xử lý cảnh báo.')
        state = self._begin_warning_resolution(job, explicit=not request.get('_automatic'))
        self._warning_active = True
        last_error = None
        try:
            self._inspect_warning_audio(job)
            self._repair_warning_inputs(job)
            self.preflight_speech(job)
            self.stage_synthesize(job)
            job['stages']['synthesize'].update(status='ready', key=self.stage_key(job, 'synthesize'), error=None)
            for round_number in range(3):
                state['phase'] = 'timing'
                try:
                    self.align_speech(job)
                    job['stages']['align'].update(status='ready', key=self.stage_key(job, 'align'), error=None)
                    last_error = None
                    break
                except Paused as error:
                    if job.get('pause_reason') != 'timing_review_required':
                        raise
                    last_error = error
                if round_number == 2:
                    break
                changed = False
                for row in job['segments']:
                    findings = (row.get('timing_quality') or {}).get('findings', [])
                    if not any(finding['code'] == 'timing_overflow' for finding in findings):
                        continue
                    if any(finding['code'] in ('source_overlap', 'timing_no_slot') for finding in findings):
                        continue  # Source adapter already attempted these; no extreme shortening.
                    attempt = self._warning_attempt(job, 'shorten', row['id'], limit=2)
                    if not attempt:
                        continue
                    try:
                        refresh_speech_edits(job)
                        self.propose_spoken_text(job, {'segment_id': row['id'], 'automatic': True})
                        proposal = row.get('speech_proposal', {})
                        if proposal.get('status') == 'proposed':
                            self.apply_spoken_text(job, {'segment_id': row['id'], 'text': proposal['text'],
                                                        'proposal_key': proposal['base_key']})
                            row['speech_override']['automatic_resolution_id'] = state['id']
                            changed = True
                        else:
                            attempt['reason'] = proposal.get('reason') or 'Chưa có lời rút gọn hợp lệ.'
                    except (ValueError, RuntimeError, OSError, providers.OllamaHTTPError) as error:
                        if self._control_error(error):
                            raise
                        attempt['reason'] = str(error)
                    self._warning_save(job)
                    self.boundary()
                if not changed:
                    break
                self.stage_synthesize(job)
                job['stages']['synthesize'].update(status='ready', key=self.stage_key(job, 'synthesize'))
            self._warning_finalize(job, last_error)
            if last_error:
                raise last_error
            job.update(status='ready', error=None)
        except Exception as error:
            if self._control_error(error):
                if not (job.get('pause_reason') == 'timing_review_required' and state.get('phase') == 'finished'):
                    state.update(state='paused', phase=state.get('phase', 'source'))
                    self._warning_save(job)
                raise
            if isinstance(error, (ValueError, OSError, RuntimeError, providers.OllamaHTTPError)):
                self._warning_finalize(job, error)
                job['pause_reason'] = 'warning_review_required'
                raise Paused('Đã xử lý các cảnh báo có thể sửa; còn mục cần kiểm tra trong báo cáo.') from error
            state.update(state='failed', error=str(error))
            self._warning_save(job)
            raise
        finally:
            self._warning_active = False

    def restore_warning_resolution(self, job, request):
        identity = request.get('resolution_id')
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
            raise ValueError('ID đợt xử lý không có trong lịch sử khôi phục.')
        entry = next((row for row in job.get('warning_resolution_history', []) if row.get('id') == identity), None)
        if not entry or entry.get('restored'):
            raise ValueError('Đợt xử lý không có trong lịch sử hoặc đã được khôi phục.')
        directory = self.jobs.directory(job['id']).resolve()
        path = directory / 'logs' / f'warning-before-{identity}.json'
        safe_tree(path)
        if Path(entry.get('snapshot_path', '')).resolve() != path or not path.is_file() or file_digest(path) != entry.get('snapshot_sha256'):
            raise ValueError('Bản lưu trước đợt xử lý không hợp lệ để khôi phục.')
        saved = read_json(path)
        if saved.get('version') != VERSION or saved.get('job', {}).get('id') != job['id']:
            raise ValueError('Bản lưu không thuộc lịch sử của dự án này.')
        before = self.jobs._paths(saved['job'], directory, False)
        if before.get('source_sha256') != job.get('source_sha256'):
            raise ValueError('Nguồn dự án không khớp bản lưu khôi phục.')
        fields = ('options', 'segments', 'metadata', 'stages', 'artifacts', 'output', 'warnings', 'translation_key',
                  'translation_identity', 'speech_groups', 'speech_group_history', 'alignment_receipt',
                  'timing_quality_summary', 'text_profile_proposal', 'translation_repair', 'audio_revision')
        exports = list(before.get('exports', []))
        known = {row['path'] for row in exports}
        exports.extend(row for row in job.get('exports', []) if row['path'] not in known)
        for field in fields:
            job.pop(field, None)
            if field in before:
                job[field] = before[field]
        job['exports'] = exports
        for record in job['stages'].values():
            if record.get('status') == 'running':
                record['status'] = 'paused'
        job.update(status='edited', error=None, revision=job.get('revision', 0) + 1)
        job.pop('pause_reason', None)
        entry.update(restored=time.time(), state='restored')
        job['warning_resolution'] = dict(version=VERSION, id=identity, snapshot_id=identity, state='restored',
            phase='finished', created=entry['created'], finished=time.time(), items=[],
            summary=dict(total=0, fixed=0, remaining=0, attempted=0, blocked=0))
        self.save_event(job)
        self.boundary()
