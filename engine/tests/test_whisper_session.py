"""Whisper ownership, fallback and recovery without depending on a local GPU."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_projects
from dubbing import perf_trace, providers
from dubbing.pipeline import Cancelled, Engine
from dubbing.source_repair import repair_source_warnings
from test_source_repair import recognized


class WhisperSessionTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        real_transcribe = providers.transcribe
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.engine = fixture.engine
        self.engine.settings.update(asr_device='cpu')
        self.root, self.source = fixture.root, fixture.source
        self.weights = providers.whisper_model_path(self.engine.settings, self.root)
        self.weights.mkdir(parents=True)
        for name in (*providers.WHISPER_FILES, 'vocabulary.json'):
            (self.weights / name).write_text('fixture', encoding='utf-8')
        self.events = []
        self.models = []
        self.controls = SimpleNamespace(load=None, decode=None, on_yield=None, close=None, unload=None)

        class Whisper:
            def __init__(model, directory, *, device, compute_type, local_files_only):
                self.events.append(('load', device, compute_type))
                if self.controls.load:
                    self.controls.load(device)
                self.models.append(model)
                model.device = device
                model.model = SimpleNamespace(unload_model=model.unload)

            def unload(model):
                self.events.append(('unload', model.device))
                if self.controls.unload:
                    self.controls.unload()

            def transcribe(model, wav, *, language, vad_filter, word_timestamps=False):
                self.assertTrue(vad_filter)
                self.events.append(('decode', model.device, language, word_timestamps))
                data = recognized('Hello.', [('Hello.', .12, .29)])[0]
                data.update(data.pop('asr_metadata'))
                if word_timestamps:
                    values = [dict(data, words=[SimpleNamespace(word='Hello.', start=.12, end=.29, probability=.99)])]
                else:
                    values = [dict(data, text='Hello', start=start, end=start+.21, avg_logprob=confidence)
                              for start, confidence in [(.05, -1.2), (.65, -1.2), (1.25, -.2)]]

                def decoded():
                    try:
                        if self.controls.decode:
                            self.controls.decode(model.device)
                        for value in values:
                            if self.controls.on_yield:
                                self.controls.on_yield()
                            yield SimpleNamespace(**value)
                    finally:
                        self.events.append(('iterator_closed', model.device))
                        if self.controls.close:
                            self.controls.close()

                return decoded(), SimpleNamespace(language=language or 'en', language_probability=.99)

        self.cuda = Mock(return_value=(1, ''))
        patches = (
            patch.object(providers, 'transcribe', real_transcribe),
            patch.object(providers, 'whisper_cuda', self.cuda),
            patch.dict(sys.modules, {'faster_whisper': SimpleNamespace(WhisperModel=Whisper),
                                     'ctranslate2': SimpleNamespace(get_supported_compute_types=lambda _: {'int8_float16'})}),
        )
        for override in patches:
            override.start()
            self.addCleanup(override.stop)

    def standalone(self, *, mode='cpu', language='auto', **kwargs):
        return providers.transcribe(Path('unused.wav'), {'asr_device': mode}, language,
                                    self.root, lambda *_: None, **kwargs)

    def create(self):
        return self.engine.dispatch({'action': 'create_project', 'source': str(self.source), 'new_project': True,
                                     'options': {'auto_resolve_warnings': True, 'source_language': 'en'}})['id']

    def test_lazy_session_borrower_does_not_close_and_owner_closes_only_once(self):
        session = providers.WhisperSession()
        self.assertEqual(self.events, [])
        trace = perf_trace.Trace()
        with perf_trace.capture(trace):
            rows = self.standalone(session=session, detailed=True, language='en')
            self.standalone(session=session, language='vi')
            self.assertNotIn(('unload', 'cpu'), self.events)
            session.close()
            session.close()
            with self.assertRaisesRegex(RuntimeError, 'đã đóng'):
                self.standalone(session=session)
        self.assertEqual(rows[0]['words'][0], dict(word='Hello.', start=.12, end=.29, probability=.99))
        self.assertEqual(len(self.models), 1)
        self.assertIn(('decode', 'cpu', 'vi', False), self.events)
        self.assertEqual(self.events.count(('unload', 'cpu')), 1)
        self.assertEqual(trace.counters['asr.session_reuse'], 1)
        self.assertEqual(trace.counters['asr.session_close'], 1)
        self.cuda.assert_not_called()

    def test_changed_weight_identity_and_requested_mode_replace_model(self):
        with providers.WhisperSession() as session:
            self.standalone(session=session)
            (self.weights / 'model.bin').write_bytes(b'updated weights')
            self.standalone(session=session)
            self.standalone(mode='auto', session=session)
        self.assertEqual([event[1:] for event in self.events if event[0] == 'load'],
                         [('cpu', 'int8'), ('cpu', 'int8'), ('cuda', 'int8_float16')])
        self.assertEqual([event[1] for event in self.events if event[0] == 'unload'], ['cpu', 'cpu', 'cuda'])

    def test_standalone_call_closes_after_success_and_after_failed_inference(self):
        self.standalone()
        self.assertEqual(self.events[-2:], [('iterator_closed', 'cpu'), ('unload', 'cpu')])
        self.controls.decode = Mock(side_effect=RuntimeError('decoder failed'))
        self.controls.unload = Mock(side_effect=RuntimeError('cleanup failed'))
        trace = perf_trace.Trace()
        with perf_trace.capture(trace), self.assertRaisesRegex(RuntimeError, 'decoder failed'):
            self.standalone()
        self.assertEqual(self.events[-2:], [('iterator_closed', 'cpu'), ('unload', 'cpu')])
        self.assertEqual(trace.counters['asr.model_release_error'], 1)

    def test_iterator_close_error_keeps_cancellation_and_runs_before_unload(self):
        running = False

        def after_yield_starts():
            nonlocal running
            running = True

        def checkpoint():
            if running:
                raise Cancelled('fixture cancellation')

        self.controls.on_yield = after_yield_starts
        self.controls.close = Mock(side_effect=RuntimeError('close failed'))
        trace = perf_trace.Trace()
        with perf_trace.capture(trace), self.assertRaisesRegex(Cancelled, 'fixture cancellation'):
            self.standalone(detailed=True, checkpoint=checkpoint)
        self.assertEqual(self.events[-2:], [('iterator_closed', 'cpu'), ('unload', 'cpu')])
        self.assertEqual(trace.counters['asr.iterator_close_error'], 1)

    def test_close_during_borrow_defers_release_until_iterator_finishes(self):
        session = providers.WhisperSession()
        self.controls.on_yield = session.close
        self.standalone(session=session, detailed=True)
        self.assertEqual(self.events[-2:], [('iterator_closed', 'cpu'), ('unload', 'cpu')])
        self.assertEqual(self.events.count(('unload', 'cpu')), 1)

    def test_auto_fallback_releases_cuda_and_reuses_cpu_for_next_window(self):
        def decode(device):
            if device == 'cuda':
                raise RuntimeError('Library cublas64_12.dll is not found')

        self.controls.decode = decode
        trace = perf_trace.Trace()
        with perf_trace.capture(trace), providers.WhisperSession() as session:
            self.standalone(mode='auto', detailed=True, session=session)
            self.standalone(mode='auto', detailed=True, session=session)
        self.assertEqual(self.events[:5], [('load', 'cuda', 'int8_float16'), ('decode', 'cuda', None, True),
                                          ('iterator_closed', 'cuda'), ('unload', 'cuda'), ('load', 'cpu', 'int8')])
        self.cuda.assert_called_once()
        self.assertEqual(trace.counters['asr.cuda_fallback'], 1)
        self.assertEqual(trace.counters['asr.effective.cpu.int8'], 2)

    def test_unavailable_cuda_load_error_oom_and_cancellation_keep_policy(self):
        def fail_with(message):
            def fail(device):
                if device == 'cuda':
                    raise RuntimeError(message)
            return fail

        for mode, message, should_fallback in (
                ('gpu', 'Library cublas64_12.dll is not found', False),
                ('auto', 'CUDA out of memory', False),
                ('auto', 'Library cublas64_12.dll is not found', True)):
            with self.subTest(mode=mode, message=message):
                self.events.clear()
                self.controls.load = fail_with(message)
                trace = perf_trace.Trace()
                with perf_trace.capture(trace):
                    if should_fallback:
                        self.standalone(mode=mode)
                    else:
                        with self.assertRaisesRegex(RuntimeError, message):
                            self.standalone(mode=mode)
                self.assertEqual(trace.counters['asr.model_load_failed'], 1)
                self.assertEqual(('load', 'cpu', 'int8') in self.events, should_fallback)
        self.controls.load = None
        self.events.clear()
        self.cuda.return_value = (0, 'no CUDA runtime')
        with self.assertRaisesRegex(RuntimeError, 'no CUDA runtime'):
            self.standalone(mode='gpu')
        self.assertEqual(self.events, [])
        self.standalone(mode='auto')
        self.assertEqual(self.events[0], ('load', 'cpu', 'int8'))

    def test_cancel_after_constructor_skips_decoding_and_releases_model(self):
        def checkpoint():
            if self.models:
                raise Cancelled('cancelled during model load')

        with self.assertRaisesRegex(Cancelled, 'cancelled during model load'):
            self.standalone(mode='auto', checkpoint=checkpoint)
        self.assertEqual(self.events, [('load', 'cuda', 'int8_float16'), ('unload', 'cuda')])

    def test_main_and_two_repairs_share_one_model_and_release_before_translate(self):
        identity = self.create()
        real_stage = self.engine.stage_translate

        def stage(*args, **kwargs):
            self.assertIsNone(self.engine._whisper_session)
            self.assertEqual(self.events[-1], ('unload', 'cpu'))
            real_stage(*args, **kwargs)

        with patch.object(self.engine, 'stage_translate', side_effect=stage):
            done = self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'translate'})
        self.assertEqual(len(self.models), 1)
        self.assertEqual([event[3] for event in self.events if event[0] == 'decode'], [False, True, True])
        self.assertEqual([row['id'] for row in done['segments']], ['1', '2', '3'])
        self.assertEqual([bool(row.get('asr_warning')) for row in done['segments']], [False, False, False])
        reopened = Engine(self.root, self.engine.settings, None, lambda _: None)
        reopened.media = self.engine.media
        self.events.clear()
        with patch.dict('os.environ', {'AIVD_WHISPER_SESSION_REUSE': '0'}):
            reopened.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'transcribe'})
        self.assertEqual(self.events, [])

    def test_three_window_repair_cache_cancel_resume_and_protection(self):
        identity = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'extract'})
        job = self.engine.jobs.load(identity)
        job['segments'] = [dict(id=str(i), start=i*.55+.05, end=i*.55+.26, text=f'Old {i}', asr_warning='Review')
                           for i in range(3)]
        before = [dict(row) for row in job['segments']]
        self.engine.jobs.save(job)
        issues = [dict(segment_id=row['id'], code='source_asr') for row in before]
        cancel = self.root / 'cancel-after-first'
        self.engine.cancel_path = cancel
        old_send = self.engine.send

        def send(event):
            if event['type'] == 'project' and event['data']['segments'][0]['text'] == 'Hello.':
                cancel.touch()

        self.engine.send = send
        with self.assertRaises(Cancelled), self.engine.working(job):
            repair_source_warnings(self.engine, job, issues)
        self.assertEqual(self.events.count(('unload', 'cpu')), 1)
        self.assertEqual(sum(event[0] == 'decode' for event in self.events), 1)
        cancel.unlink()
        self.engine.send = old_send
        job = self.engine.jobs.load(identity)
        self.assertEqual([row['text'] for row in job['segments']], ['Hello.', 'Old 1', 'Old 2'])
        with self.engine.working(job):
            self.assertEqual([row['status'] for row in repair_source_warnings(self.engine, job, issues[1:])],
                             ['fixed', 'fixed'])
        self.assertEqual(len(self.models), 2)
        self.assertEqual(sum(event[0] == 'decode' for event in self.events), 3)
        self.events.clear()
        job['segments'] = before
        with patch.dict('os.environ', {'AIVD_WHISPER_SESSION_REUSE': '0'}), self.engine.working(job):
            self.assertEqual([row['status'] for row in repair_source_warnings(self.engine, job, issues)], ['fixed']*3)
        self.assertEqual(self.events, [])
        for row in job['segments']:
            row.update(source_manual=True, translation_manual=True, asr_warning='Manual review')
        with self.engine.working(job):
            self.assertEqual([row['status'] for row in repair_source_warnings(self.engine, job, issues)], ['unresolved']*3)
        self.assertEqual(self.events, [])

    def test_repair_only_request_reuses_one_model_and_rollback_keeps_output(self):
        def run():
            identity = self.create()
            self.engine.dispatch({'action': 'run', 'job_id': identity, 'stop_after': 'extract'})
            job = self.engine.jobs.load(identity)
            job['segments'] = [dict(id=str(i), start=i*.55+.05, end=i*.55+.26, text=f'Old {i}', asr_warning='Review')
                               for i in range(3)]
            self.engine.jobs.save(job)
            issues = [dict(segment_id=row['id'], code='source_asr') for row in job['segments']]
            with self.engine.working(job):
                outcomes = repair_source_warnings(self.engine, job, issues)
            self.assertEqual([item['status'] for item in outcomes], ['fixed']*3, outcomes)
            return [(row['id'], row['text'], row['start'], row['end']) for row in job['segments']]

        optimized = run()
        self.assertEqual(len(self.models), 1)
        with patch.dict('os.environ', {'AIVD_WHISPER_SESSION_REUSE': '0'}):
            self.assertEqual(run(), optimized)
        self.assertEqual(len(self.models), 4)
