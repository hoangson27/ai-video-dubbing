"""Reference parity and request lifetime for Phase 2B projections."""

import copy
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import perf_trace, projection_reuse, providers, speech_timing
from dubbing.manual_audio import select_manual_take
from dubbing.pipeline import job_options
from dubbing.spoken import spoken_input
from dubbing.text_workflow import assess_rows
from dubbing.timing_workflow import project_timing_view
from test_workflow import tone


@contextmanager
def projection(project_id, *, enabled=True):
    value = '1' if enabled else '0'
    with patch.dict(os.environ, {'AIVD_ALIGNMENT_PLAN_REUSE': value, 'AIVD_PROJECT_SPEECH_VIEW_REUSE': value}):
        token = projection_reuse.begin(project_id)
        try:
            yield
        finally:
            projection_reuse.end(token)


def fixture():
    rows = []
    for index in range(3):
        text = f'Mời bạn vào phòng {index}.'
        rows.append(dict(id=str(index), start=float(index), end=index+.65, text=text, translation=text,
                         audio_path=f'{index}.wav', audio_key=f'key-{index}', spoken_text=text,
                         audio_measurement=dict(audio_key=f'key-{index}', frames=36_000,
                                                rate=48_000, fingerprint=f'pcm-{index}')))
    return dict(id='fixture', segments=rows, metadata={'duration': 3.0},
                options=job_options({'source_language': 'vi', 'auto_resolve_warnings': False}))


class ProjectionReuseTests(unittest.TestCase):
    def test_preview_equals_reference_and_is_mutation_safe(self):
        job = fixture()
        reference = speech_timing.assess_project_timing(job)
        trace = perf_trace.Trace()
        with projection(job['id']), perf_trace.capture(trace):
            first = speech_timing.assess_project_timing(job)
            self.assertEqual(first, reference)
            first['slots'][0]['measurement']['frames'] = -1
            first['quality']['0']['findings'].clear()
            second = speech_timing.assess_project_timing(job)
            self.assertEqual(second, reference)
        self.assertEqual(trace.spans['align.full_plan']['count'], 1)
        self.assertEqual(trace.counters['align.preview_plan_hit'], 1)

    def test_planner_dependency_changes_are_misses_with_reference_parity(self):
        def select_new_take(job):
            row = job['segments'][0]
            row.update(audio_path='new.wav', audio_key='new')
            row['audio_measurement'].update(audio_key='new', fingerprint='new')

        changes = {
            'order': lambda job: job['segments'].reverse(),
            'duration': lambda job: job['metadata'].update(duration=3.25),
            'cue timing': lambda job: job['segments'][0].update(start=.02, end=.40),
            'speech duration': lambda job: job['segments'][0]['audio_measurement'].update(frames=96000),
            'selected take': select_new_take,
            'voice and speed': lambda job: job['options'].update(voice='Mai Anh', speed=1.15),
            'schedule constraints': lambda job: job['options'].update(fit_speech_to_cues=True, auto_resolve_warnings=True),
            'manual timing': lambda job: job['segments'][0].update(audio_manual=True, end=.62),
            'invalid receipt': lambda job: job['segments'][0].update(audio_measurement_error={'code': 'audio_stale'}),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                job = fixture()
                trace = perf_trace.Trace()
                with projection(job['id']), perf_trace.capture(trace):
                    speech_timing.assess_project_timing(job)
                    change(job)
                    optimized = speech_timing.assess_project_timing(job)
                self.assertEqual(optimized, speech_timing.assess_project_timing(job))
                self.assertEqual(trace.spans['align.full_plan']['count'], 2)
                self.assertEqual(trace.counters['align.preview_plan_hit'], 0)

    def test_saved_timing_and_elastic_option_are_projected_after_plan_lookup(self):
        job = fixture()
        initial = speech_timing.assess_project_timing(job)
        persisted = copy.deepcopy(initial['quality']['0'])
        persisted['metrics']['rendered_frames'] = 123
        trace = perf_trace.Trace()
        with projection(job['id']), perf_trace.capture(trace):
            speech_timing.assess_project_timing(job)
            job['segments'][0]['timing_quality'] = persisted
            job['options']['elastic_timing'] = True
            second = speech_timing.assess_project_timing(job)
            self.assertEqual(second['quality']['0']['metrics']['rendered_frames'], 123)
            self.assertEqual(trace.counters['align.preview_plan_hit'], 1)
            # The preview uses the currently selected evidence, including absence of a WAV.
            job['segments'][1]['audio_path'] = None
            projected = project_timing_view(copy.deepcopy(job))
        self.assertEqual(projected, project_timing_view(copy.deepcopy(job)))
        self.assertEqual(trace.spans['align.full_plan']['count'], 2)

    def test_invalid_plan_and_nonportable_measurement_do_not_seed_cache(self):
        job = fixture()
        trace = perf_trace.Trace()
        with projection(job['id']), perf_trace.capture(trace):
            job['metadata']['duration'] = -1
            for _ in range(2):
                with self.assertRaises(ValueError):
                    speech_timing.assess_project_timing(job)
            job['metadata']['duration'] = 3
            job['segments'][0]['audio_measurement']['legacy'] = [1, 2]
            speech_timing.assess_project_timing(job)
            job['segments'][0]['audio_measurement']['legacy'] = (1, 2)
            for _ in range(2):
                report = speech_timing.assess_project_timing(job)
                self.assertIsInstance(report['slots'][0]['measurement']['legacy'], tuple)
        self.assertEqual(trace.spans['align.full_plan']['count'], 5)
        self.assertEqual(trace.counters['align.preview_plan_hit'], 0)

    def test_memo_scope_and_project_are_isolated(self):
        job = fixture()
        other = copy.deepcopy(job)
        other['id'] = 'other'
        trace = perf_trace.Trace()
        with perf_trace.capture(trace):
            with projection(job['id']):
                speech_timing.assess_project_timing(job)
                speech_timing.assess_project_timing(other)
                with projection(job['id'], enabled=False):
                    speech_timing.assess_project_timing(job)
                speech_timing.assess_project_timing(job)
            with projection(job['id']):
                speech_timing.assess_project_timing(job)
        self.assertEqual(trace.spans['align.full_plan']['count'], 4)
        self.assertEqual(trace.counters['align.preview_plan_hit'], 1)
        self.assertIsNone(projection_reuse.current(job['id']))

    def test_speech_assessment_edits_and_receipts_are_current(self):
        job = fixture()
        row = job['segments'][0]
        trace = perf_trace.Trace()
        with projection(job['id']), perf_trace.capture(trace):
            original = assess_rows(job, project_view=True)
            original[0]['blockers'].append({'code': 'private'})
            self.assertEqual(assess_rows(job, project_view=True), assess_rows(job))
            row['translation'] = 'Mời bạn ngồi.'
            row['translation_manual'] = True
            row['translation_needs_review'] = True
            changed = assess_rows(job, project_view=True)
            self.assertEqual(changed, assess_rows(job))
            row['speech_quality'] = {'normalizer_key': changed[0]['normalizer_key'], 'normalizer_checked': True,
                                     'blockers': [{'code': 'tts_temporary', 'message': 'ignored'},
                                                  {'code': 'tts_empty', 'message': 'receipt'}]}
            self.assertEqual(assess_rows(job, project_view=True), assess_rows(job))
            row['speech_quality']['dropped_spans'] = None
            current = assess_rows(job, project_view=True)
            self.assertEqual(current, assess_rows(job))
            self.assertIsNone(current[0]['dropped_spans'])
        self.assertEqual(trace.counters['view.speech_cache_miss'], 6)
        self.assertEqual(trace.counters['view.speech_cache_hit'], 9)

    def test_real_view_projects_progress_warning_history_and_manual_file_state(self):
        project = test_projects.ProjectTests()
        project.setUp()
        self.addCleanup(project.doCleanups)
        engine = project.engine
        job = engine.jobs.create(project.source, fixture()['options'], new_project=True)
        job.update(metadata={'duration': 3}, segments=fixture()['segments'])
        directory = engine.jobs.directory(job['id'])
        for row in job['segments']:
            row['audio_path'] = str(directory/'05-voice'/f"{row['id']}.wav")
        row = job['segments'][0]
        selected = Path(row['audio_path'])
        tone(selected, .1)
        select_manual_take(row, job['options'], selected, spoken_input(row, job['options']))
        engine.measure_segment_audio(row)
        engine.jobs.save(job)
        flags = {'AIVD_ALIGNMENT_PLAN_REUSE': '1', 'AIVD_PROJECT_SPEECH_VIEW_REUSE': '1'}
        trace = perf_trace.Trace()
        with patch.dict(os.environ, flags), perf_trace.capture(trace), engine.working(job, timed=True):
            first = engine.jobs.view(job)
            self.assertEqual(first['segments'][0]['manual_take_status'], 'confirmed')
            job['stages']['synthesize']['completed'] = 2
            job['warning_resolution'] = {'state': 'paused', 'attempts': {'shorten:0': {'count': 2}}}
            job['segments'][1]['warning'] = 'Cảnh báo mới'
            job['exports'] = [{'path': str(directory/'07-output'/'example.mp4')}]
            selected.write_bytes(b'broken')
            second = engine.jobs.view(job)
            self.assertEqual(second['stages']['synthesize']['completed'], 2)
            self.assertEqual(second['warning_resolution']['attempts']['shorten:0']['count'], 2)
            self.assertEqual(second['segments'][1]['warning'], 'Cảnh báo mới')
            self.assertEqual(second['segments'][0]['manual_take_status'], 'invalid')
            self.assertEqual(second['exports'], job['exports'])
        self.assertGreater(trace.counters['align.preview_plan_hit'], 0)
        self.assertGreater(trace.counters['view.speech_cache_bypass'], 0)
        self.assertIsNone(projection_reuse.current(job['id']))

    def test_transient_language_detector_failure_is_retried(self):
        job = fixture()
        row = job['segments'][0]
        job['segments'] = [row]
        row['text'] = 'Please enter the room.'
        job['options']['source_language'] = 'en'
        transient = providers.LanguageValidationUnavailable('temporary detector failure')
        vietnamese = dict(language='vi', confidence=.99, discovery_confidence=.99,
                          vietnamese=.99, source_supported=True)
        trace = perf_trace.Trace()
        with projection(job['id']), perf_trace.capture(trace):
            with patch('dubbing.speech_quality._language_evidence', side_effect=(transient, vietnamese)) as detector:
                first = assess_rows(job, project_view=True)
                second = assess_rows(job, project_view=True)
                third = assess_rows(job, project_view=True)
                self.assertEqual(detector.call_count, 2)
        self.assertEqual([issue['code'] for issue in first[0]['warnings']], ['language_uncertain'])
        self.assertEqual(second, third)
        self.assertFalse(second[0]['warnings'])
        self.assertEqual(trace.counters['view.speech_cache_miss'], 2)
        self.assertEqual(trace.counters['view.speech_cache_hit'], 1)
