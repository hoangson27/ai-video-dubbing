"""Bounded automatic remediation of current warning evidence."""
import copy
import tempfile
import time
import uuid
import wave
from pathlib import Path

from . import perf_trace, providers
from .jobs import digest
from .project_edits import TRANSLATION_REVIEW, protected_translation, translation_repair_key

VERSION = 'warning-resolution-v3'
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
                    row.get('asr_warning'), row.get('source_manual'), row.get('translation_manual'),
                    row.get('audio_manual'), row.get('manual_take_pending'), row.get('manual_take_revision'))
                   for row in job.get('segments', [])], job.get('settings'))


@perf_trace.timed("align.warning_collection")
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
        if (not explicit and isinstance(current, dict) and current.get('version') == VERSION
                and current.get('input_key') == repair_input_key(job)
                and current.get('state') not in ('restored', 'failed')):
            if current['state'] == 'paused':
                current['state'] = 'running'
            return current
        issues = collect_warning_issues(job)
        state = dict(version=VERSION, state='running', phase='source', created=time.time(),
                     items=[dict(issue, status='pending', reason='Chờ xử lý.') for issue in issues],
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
        perf_trace.count("warnings.attempt." + phase)
        if phase in ("translation", "shorten") and attempt['count'] > 1:
            perf_trace.count("warnings.translation_retry")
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

    @staticmethod
    def _warning_outcome(state, outcome):
        key = outcome['segment_id'], outcome['code']
        state.setdefault('outcomes', {})[f'{key[0]}:{key[1]}'] = outcome
        if outcome['status'] == 'unresolved':
            for item in state['items']:
                if (item['segment_id'], item['code']) == key:
                    item.update(status='unresolved', reason=outcome['reason'])
                    break

    def _repair_warning_source(self, job, issues):
        from .source_repair import repair_source_warnings
        state = job['warning_resolution']
        source = [issue for issue in issues if issue['code'] in SOURCE_CODES]
        if source:
            def attempt(issue):
                return self._warning_attempt(job, 'source', f"{issue['segment_id']}:{issue['code']}")

            for outcome in repair_source_warnings(self, job, source, attempt=attempt):
                if outcome['reason']:
                    self._warning_outcome(state, outcome)
            self._warning_save(job)

    def _repair_warning_inputs(self, job):
        from .speech_edits import refresh_speech_edits, validate_spoken_edit
        state = job['warning_resolution']
        try:
            self._repair_warning_source(job, collect_warning_issues(job))
        finally:
            self.close_whisper_session()
        with self.translation_scope(job, repair_group=True):
            self._repair_warning_translations(job, state)
        refresh_speech_edits(job)
        for row in job['segments']:
            self.checkpoint()
            if protected_translation(row):
                continue
            override = row.get('speech_override')
            if isinstance(override, dict) and override.get('status') == 'stale':
                attempt = self._warning_attempt(job, 'stale_speech', row['id'])
                if attempt:
                    try:
                        text = validate_spoken_edit(row, job['options'], override.get('text'))
                        self.apply_spoken_text(job, {'segment_id': row['id'], 'text': text}, record_history=False)
                    except (ValueError, RuntimeError, OSError) as error:
                        if self._control_error(error):
                            raise
                        self.clear_spoken_text(job, {'segment_id': row['id']}, record_history=False)
                        attempt['reason'] = f'Đã dùng bản dịch hiện tại: {error}'
        self._warning_save(job)

    def _repair_warning_translations(self, job, state):
        from .ollama_session import TranslationSessionInvalidated

        # One translation attempt per cue handles all its translation findings.
        groups = {}
        for issue in collect_warning_issues(job):
            if issue['code'] in TEXT_CODES:
                groups.setdefault(issue['segment_id'], []).append(issue)
        for identity, issues in groups.items():
            if protected_translation(self.find_segment(job, identity)):
                for issue in issues:
                    self._warning_outcome(state, dict(issue, status='unresolved', reason=TRANSLATION_REVIEW))
                continue
            attempt = self._warning_attempt(job, 'translation', identity)
            if not attempt:
                continue
            try:
                self.segment_action(job, {'action': 'retranslate_segment', 'segment_id': identity}, automatic=True)
            except (ValueError, RuntimeError, OSError, providers.OllamaHTTPError) as error:
                if self._control_error(error) or isinstance(error, TranslationSessionInvalidated):
                    raise
                attempt['reason'] = str(error)
            self._warning_save(job)
            self.boundary()

    def prepare_warning_inputs(self, job, *, source_only=False):
        """Repair source before translation and validate all inputs before TTS."""
        if getattr(self, '_warning_active', False) or not automatic_warnings(job.get('options', {})):
            return
        issues = collect_warning_issues(job)
        if source_only:
            issues = [issue for issue in issues if issue['code'] in SOURCE_CODES]
        if not issues:
            return
        state = self._begin_warning_resolution(job)
        if state['state'] in ('completed', 'needs_review'):
            return
        self._warning_active = True
        try:
            if source_only:
                self._repair_warning_source(job, issues)
            else:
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
        state['input_key'] = repair_input_key(job)
        self._warning_save(job)

    def _fit_warning_speech(self, job):
        from .speech_edits import refresh_speech_edits
        from .speech_timing import MAX_FIT_SPEED, TIMING_TOLERANCE, blocked_cues, build_plan, measure_audio
        from .spoken import spoken_input
        from .voice_options import selected_voice

        changed = retry = False
        speech = None
        signature = self.tts_key()
        directory = self.jobs.directory(job['id']) / '05-voice'
        measurements = {cue['id']: cue.get('audio_measurement_error') or cue.get('audio_measurement')
                        for cue in job['segments']}
        duration = job['metadata']['duration']
        published_blockers = {cue['id'] for cue in job['segments']
                              if (cue.get('timing_quality') or {}).get('status') == 'blocked'}
        for row in job['segments']:
            findings = (row.get('timing_quality') or {}).get('findings', [])
            overflow = next((finding for finding in findings if finding['code'] == 'timing_overflow'), None)
            if (not overflow or protected_translation(row)
                    or any(finding['code'] in ('source_overlap', 'timing_no_slot') for finding in findings)):
                continue
            metrics = overflow['metrics']
            current = spoken_input(row, job['options'])
            words = len(current.split())
            fit_frames = max(0, int(metrics['capacity_frames'] * MAX_FIT_SPEED) - TIMING_TOLERANCE)
            if words <= 1 or not fit_frames or not metrics['audio_frames']:
                continue
            attempt = self._warning_attempt(job, 'shorten', row['id'], limit=2)
            if not attempt:
                continue
            try:
                target = max(1, min(words - 1, int(words * fit_frames / metrics['audio_frames'] * .9 ** attempt['count'])))
                refresh_speech_edits(job)
                revision, key = job.get('revision', 0), translation_repair_key(job, row)
                self.propose_spoken_text(job, {'segment_id': row['id'], 'spoken_budget': target,
                                               'tight_dubbing': attempt['count'] > 1})
                self.translation_repair_target(job, row['id'], revision, key, automatic=True)
                proposal = row.get('speech_proposal', {})
                if proposal.get('status') == 'proposed':
                    if speech is None:
                        speech = self.speech_provider(signature)
                    with tempfile.TemporaryDirectory(prefix='.timing-candidate-', dir=directory) as staging:
                        trial = Path(staging) / 'candidate.wav'
                        options = dict(job['options'], voice=selected_voice(row, job['options']))
                        self.speech_file(speech, proposal['text'], options, signature, trial)
                        measurement = measure_audio(trial)
                        candidate = dict(measurement, audio_key=row.get('audio_key'))
                        resolves = measurement['frames'] <= fit_frames
                        if not resolves:
                            plan = build_plan(job['segments'], duration, measurements | {row['id']: candidate},
                                              options=job['options'])
                            blockers = blocked_cues(plan)
                            resolves = row['id'] not in blockers and blockers <= published_blockers
                        if resolves:
                            self.translation_repair_target(job, row['id'], revision, key, automatic=True)
                            output = directory / f"voice-{uuid.uuid4().hex}.wav"
                            trial.replace(output)
                            try:
                                self.apply_spoken_text(job, {'segment_id': row['id'], 'text': proposal['text'],
                                                            'proposal_key': proposal['base_key']}, record_history=False,
                                                       prepared_audio=(output, measurement, signature))
                            finally:
                                if row.get('audio_path') != str(output):
                                    output.unlink(missing_ok=True)
                            measurements[row['id']] = row['audio_measurement']
                            perf_trace.count("align.trial_wav_reused")
                            changed = True
                        else:
                            attempt['reason'] = 'Lời đọc rút gọn vẫn vượt khung sau khi đo âm thanh.'
                            proposal.update(status='rejected', reason=attempt['reason'])
                            retry |= attempt['count'] < 2
                else:
                    attempt['reason'] = proposal.get('reason') or 'Chưa có lời rút gọn hợp lệ.'
                    retry |= proposal.get('status') == 'rejected' and attempt['count'] < 2
            except (ValueError, RuntimeError, OSError, providers.OllamaHTTPError) as error:
                if self._control_error(error):
                    raise
                attempt['reason'] = str(error)
            self._warning_save(job)
            self.boundary()
        return changed, retry

    def resolve_warnings(self, job, request):
        from .pipeline import Paused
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
            needs_alignment = True
            for round_number in range(3):
                state['phase'] = 'timing'
                if needs_alignment:
                    job['stage'] = 'align'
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
                needs_alignment, retry = self._fit_warning_speech(job)
                if not needs_alignment and not retry:
                    break
                if needs_alignment:
                    self.stage_synthesize(job)
                    job['stages']['synthesize'].update(status='ready', key=self.stage_key(job, 'synthesize'))
            if last_error and job['options'].get('elastic_timing'):
                self.align_speech(job, elastic=True)
                job['stages']['align'].update(status='ready', key=self.stage_key(job, 'align'), error=None)
                last_error = None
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
                raise Paused(str(error)) from error
            state.update(state='failed', error=str(error))
            self._warning_save(job)
            raise
        finally:
            self._warning_active = False
