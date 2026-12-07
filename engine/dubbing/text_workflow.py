"""Explicit text-quality, selected repair and profile proposal operations."""
import json
import uuid

from . import perf_trace, providers
from .jobs import digest, write_json


def assess_rows(job, *, check_normalizer=False, project_view=False):
    from .speech_quality import assess_text

    rows = job.get('segments', [])
    options = job.get('options') or {}
    if project_view and not check_normalizer:
        from . import projection_reuse
        scope = projection_reuse.current(job.get('id'))
        if scope is not None and scope.speech is not None:
            return projection_reuse.speech_rows(rows, options, assess_text, providers.vieneu_normalizer_version(), scope.speech)
    return [assess_text(row, options, check_normalizer=check_normalizer) for row in rows]


def quality_summary(assessments):
    return {
        'processed': sum(row.get('translation') is not None for row in assessments),
        'ready': sum(row['status'] in ('ready', 'review') for row in assessments),
        'blocked': sum(row['status'] == 'blocked' for row in assessments),
        'review': sum(bool(row.get('warnings')) for row in assessments),
    }


class TextWorkflow:
    @perf_trace.timed("tts.preflight")
    def preflight_speech(self, job, *, segment_ids=None, use_manual_take=True):
        from .speech_quality import assess_text
        from .speech_edits import refresh_speech_edits

        refresh_speech_edits(job)
        selected = set(segment_ids) if segment_ids is not None else None
        blocked = []
        for row in job.get('segments', []):
            if selected is not None and row['id'] not in selected:
                continue
            self.checkpoint()
            assessment = assess_text(row, job['options'], check_normalizer=True, use_manual_take=use_manual_take)
            row['speech_quality'] = assessment
            if assessment['status'] in ('blocked', 'pending'):
                reasons = '; '.join(item['message'] for item in assessment.get('blockers', []))
                blocked.append(f"{row['id']}: {reasons or 'chưa có lời đọc'}")
        if blocked:
            shown = blocked[:20]
            extra = f' (và {len(blocked) - 20} đoạn khác)' if len(blocked) > 20 else ''
            raise ValueError('Cần sửa lời đọc trước khi tạo giọng hoặc xuất mới. Đoạn '
                             + ' | '.join(shown) + extra)

    def start_response_capture(self, job):
        self._text_response_capture = {'job_id': job['id'], 'seen': set(), 'responses': [], 'path': None,
                                       'previous': job.get('artifacts', {}).get('translation_responses'), 'bytes': 0}

    @perf_trace.timed("translation.persist_responses")
    def persist_response_records(self, job, batch):
        records = getattr(batch, 'receipts', None)
        if not records:
            return
        capture = getattr(self, '_text_response_capture', None)
        if not capture or capture['job_id'] != job['id']:
            self.start_response_capture(job)
            capture = self._text_response_capture
        for record in records:
            identity = digest(record)
            if identity in capture['seen']:
                continue
            # An index is bounded, while older immutable records remain reachable.
            size = len(json.dumps(record, ensure_ascii=False).encode('utf-8'))
            if capture['responses'] and (len(capture['responses']) >= 128 or capture['bytes'] + size > 8 * 1024 * 1024):
                capture.update(previous=str(capture['path']), path=None, responses=[], bytes=0)
            if capture['path'] is None:
                capture['path'] = self.jobs.directory(job['id']) / '04-translation' / f'responses-{uuid.uuid4().hex[:12]}.json'
            capture['responses'].append(record)
            capture['bytes'] += size
            payload = {'version': 1, 'responses': capture['responses']}
            if capture['previous']:
                from pathlib import Path
                payload['previous'] = Path(capture['previous']).name
            write_json(capture['path'], payload)
            capture['seen'].add(identity)
            job['artifacts']['translation_responses'] = str(capture['path'])

    def repair_translations(self, job, request):
        with self.translation_scope(job):
            return self._repair_translations(job, request)

    def _repair_translations(self, job, request):
        from .project_edits import TRANSLATION_REVIEW, protected_translation, translation_repair_key
        from .speech_quality import assess_text
        from .stages import invalidate

        by_id = {row['id']: row for row in job['segments']}
        requested = request.get('segment_ids')
        if requested is None:
            previous = job.get('translation_repair')
            if isinstance(previous, dict) and not previous.get('done') and isinstance(previous.get('ids'), list):
                requested = previous['ids']
            else:
                requested = [row['id'] for row in job['segments'] if not protected_translation(row)
                             and assess_text(row, job['options'])['status'] == 'blocked']
        if (not isinstance(requested, list) or any(not isinstance(key, str) or key not in by_id for key in requested)
                or len(set(requested)) != len(requested)):
            raise ValueError('Danh sách đoạn cần sửa bị trùng hoặc không tồn tại.')
        if any(protected_translation(by_id[key]) for key in requested):
            raise ValueError(TRANSLATION_REVIEW)
        if not requested:
            job['status'] = 'ready'
            return
        requested = [row['id'] for row in job['segments'] if row['id'] in set(requested)]
        identity = self.effective_translation_identity(job)
        self.reconcile_translation(job, identity=identity, automatic=True)
        from .consistency import translation_profile
        dependencies = {name: job['options'].get(name, '') for name in ('style', 'glossary', 'target_language')}
        dependencies['profile'] = translation_profile(job['options'])
        key = digest('selected-repair-v1', requested, [(key, by_id[key]['text']) for key in requested],
                     [(row['id'], row['text']) for row in job['segments']], dependencies,
                     self.current_translation_identity())
        state = job.get('translation_repair')
        if isinstance(state, dict) and not state.get('done') and state.get('key') != key:
            state.update(done=True, invalidated=True)
            raise ValueError('Ngữ cảnh hoặc model dịch đã thay đổi. Kết quả đã lưu được giữ nguyên; hãy chọn lại các đoạn cần sửa.')
        if not isinstance(state, dict) or state.get('key') != key or state.get('done'):
            state = {'key': key, 'ids': requested, 'completed_ids': [], 'done': False}
            job['translation_repair'] = state
        if (not isinstance(state.get('completed_ids'), list)
                or not set(state['completed_ids']) <= set(requested)):
            raise ValueError('Checkpoint sửa bản dịch không hợp lệ.')
        pending = set(requested) - set(state['completed_ids'])
        existing = {row['id']: row.get('translation') if isinstance(row.get('translation'), str) else ''
                    for row in job['segments'] if row['id'] not in pending}
        reasons = {key: '; '.join(item['message'] for item in assess_text(by_id[key], job['options'])['blockers'])
                   for key in pending}
        invalidate(job, 'synthesize')
        revision = job.get('revision', 0)
        inputs = {cue_id: translation_repair_key(job, by_id[cue_id]) for cue_id in pending}
        self.start_response_capture(job)

        def accepted(batch):
            if not isinstance(batch, dict):
                raise ValueError('Nhóm bản dịch sửa không hợp lệ.')
            issues = getattr(batch, 'issues', {})
            candidates = []
            for cue_id, text in batch.items():
                if cue_id not in pending or cue_id in state['completed_ids']:
                    continue
                if not isinstance(text, str):
                    raise ValueError('Nội dung bản dịch sửa không hợp lệ.')
                row = self.translation_repair_target(job, cue_id, revision, inputs[cue_id], automatic=True)
                candidates.append((row, text))
            self.persist_response_records(job, batch)
            for row, text in candidates:
                self.apply_translation_edit(job, row, text, 'retranslate_segment', issues.get(row['id']))
                row['translation_prompt_version'] = providers.translation_prompt_version(self.settings)
                state['completed_ids'].append(row['id'])
            if candidates:
                self.finish_translation_edits(job, identity)
                self.persist_translation(job)
                self.save_event(job)
                self.progress('translate', 38 + 12 * len(state['completed_ids']) / len(requested),
                              f"Đã xử lý {len(state['completed_ids'])}/{len(requested)} đoạn cần sửa.",
                              segment_id=candidates[-1][0]['id'])
                self.boundary()

        result = self.translation_provider().translate(
            job['segments'], job['options'], self.log, existing=existing, on_batch=accepted, repair_issues=reasons)
        accepted(result)
        if pending - set(state['completed_ids']):
            raise ValueError('Model chưa trả đủ đoạn được yêu cầu sửa; kết quả đã nhận được giữ nguyên.')
        state['done'] = True
        self.finish_translation_edits(job, identity)
        job['status'] = 'ready'

    def propose_text_profile(self, job):
        from .text_profile import PROFILE_PROMPT_VERSION, merge_profile_proposals, profile_windows, propose_profile_window

        if not job.get('segments'):
            raise ValueError('Cần có lời nguồn trước khi đề xuất hồ sơ nhất quán.')
        windows = profile_windows(job['segments'])
        key = digest(PROFILE_PROMPT_VERSION, windows, providers.translation_identity(self.settings))
        state = job.get('text_profile_proposal')
        if not isinstance(state, dict) or state.get('key') != key:
            state = {'key': key, 'profile': {'version': 1, 'topic': '', 'terms': []},
                     'completed': 0, 'total': len(windows), 'results': []}
            job['text_profile_proposal'] = state
        if (type(state.get('completed')) is not int or not 0 <= state['completed'] <= len(windows)
                or not isinstance(state.get('results'), list) or len(state['results']) != state['completed']):
            raise ValueError('Checkpoint đề xuất hồ sơ không hợp lệ.')
        self.start_response_capture(job)
        for index in range(state['completed'], len(windows)):
            self.checkpoint()
            def accepted(proposal):
                if state['completed'] > index:
                    return
                proposal = dict(proposal)
                receipt = proposal.pop('_receipt', None)
                if receipt:
                    self.persist_response_records(job, providers.TranslationBatch(receipts=[receipt]))
                state['results'].append(proposal)
                state['profile'] = merge_profile_proposals(state['results'])
                state['completed'] = index + 1
                self.save_event(job)
                self.progress('translate', 100 * state['completed'] / max(1, state['total']),
                              f"Đề xuất hồ sơ {state['completed']}/{state['total']} nhóm lời nguồn.")
                self.boundary()
            proposal = propose_profile_window(windows[index], self.settings, self.log, on_result=accepted)
            accepted(proposal)
        job['status'] = 'ready'
