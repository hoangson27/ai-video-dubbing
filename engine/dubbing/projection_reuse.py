"""Bounded, request-local reuse of read-only project projections."""

import copy
import os
from contextvars import ContextVar

from . import perf_trace


_ACTIVE = ContextVar('project_projection', default=None)
MAX_PLAN_CUES = 5_000
MAX_SPEECH_ENTRIES = 4_096
_SPEECH_INPUTS = (
    'text', 'translation', 'start', 'end', 'translation_stale', 'translation_needs_review',
    'asr_metadata', 'asr_warning', 'source_boundary_warning', 'translation_generation_issue',
    'translation_error',
)


class ProjectionReuse:
    def __init__(self, project_id, *, plans, speech):
        self.project_id = project_id
        self.plans = plans
        self.speech = {} if speech else None
        self.plan_key = None
        self.plan_result = None


def begin(project_id):
    plans = os.environ.get('AIVD_ALIGNMENT_PLAN_REUSE') == '1'
    speech = os.environ.get('AIVD_PROJECT_SPEECH_VIEW_REUSE') == '1'
    scope = ProjectionReuse(project_id, plans=plans, speech=speech) if project_id and (plans or speech) else None
    return _ACTIVE.set(scope)


def end(token):
    _ACTIVE.reset(token)


def current(project_id):
    scope = _ACTIVE.get()
    return scope if scope is not None and scope.project_id == project_id else None


def speech_rows(rows, options, assess, normalizer_version, cache):
    """Reuse only ordinary cue assessments with no file-backed manual status."""
    speech_options = {k: options[k] for k in ('source_language', 'target_language', 'pronunciations', 'text_profile')
                      if k in options}
    results = []
    for row in rows:
        identity = row.get('id')
        previous = row.get('speech_quality') or {}
        if (not isinstance(identity, str) or row.get('audio_manual') or row.get('manual_take_pending')
                or row.get('speech_override') is not None
                or not isinstance(previous, dict)
                or (identity not in cache and len(cache) >= MAX_SPEECH_ENTRIES)):
            results.append(assess(row, options))
            perf_trace.count('view.speech_cache_bypass')
            continue
        receipt = None
        if previous.get('normalizer_checked') is True:
            receipt = {k: previous[k] for k in ('normalizer_key', 'blockers', 'dropped_spans') if k in previous}
        with perf_trace.span('view.speech_cache_key'):
            key = repr((speech_options, normalizer_version, receipt, tuple(row.get(k) for k in _SPEECH_INPUTS)))
        entry = cache.get(identity)
        if entry is not None and entry[0] == key:
            perf_trace.count('view.speech_cache_hit')
            with perf_trace.span('view.speech_cache_copy'):
                results.append(copy.deepcopy(entry[1]))
            continue
        perf_trace.count('view.speech_cache_miss')
        result = assess(row, options)
        # A detector can be temporarily unavailable, so check uncertain results again.
        if not any(item['code'] == 'language_uncertain' for item in result['warnings']):
            with perf_trace.span('view.speech_cache_copy'):
                cache[identity] = key, copy.deepcopy(result)
        results.append(result)
    perf_trace.maximum('view.speech_cache_entries_peak', len(cache))
    return results
