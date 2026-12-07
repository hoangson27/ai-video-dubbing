"""Hy-MT session, Ollama ownership and handoff without live GPU dependencies."""

import copy
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_projects
from dubbing import perf_trace, providers
from dubbing.ollama_session import TranslationSession, TranslationSessionInvalidated
from dubbing.pipeline import Cancelled, Paused


MODEL = providers.OLLAMA_DEFAULT_MODEL
DIGEST = 'a' * 64
OTHER_DIGEST = 'b' * 64
REAL_TRANSLATOR = providers.OllamaTranslator
REAL_IDENTITY = providers.translation_identity


class OllamaFixture:
    def __init__(self):
        self.generation = (17, 91)
        self.digest = DIGEST
        self.resident = False
        self.available = True
        self.vram = 1_000_000
        self.calls = []
        self.on_chat = None
        self.release_error = None

    def request(self, endpoint, payload=None, **_):
        self.calls.append((endpoint, copy.deepcopy(payload)))
        model = dict(name=MODEL, digest=self.digest, size=123, details={'quantization_level': 'Q8_0'})
        if endpoint == '/api/tags':
            return {'models': [model] if self.available else []}
        if endpoint == '/api/version':
            return {'version': '0.40.16'}
        if endpoint == '/api/ps':
            return {'models': [dict(model, size_vram=self.vram)] if self.resident else []}
        if endpoint == '/api/generate':
            if self.release_error:
                raise self.release_error
            self.resident = False
            return {'done': True}
        if endpoint == '/api/chat':
            self.resident = True
            if self.on_chat is not None:
                result = self.on_chat()
                if result is not None:
                    return result
            return {'model': MODEL, 'done': True, 'done_reason': 'stop', 'message': {'content': 'Tôi đã khóa van.'}}
        raise AssertionError(endpoint)

    def count(self, endpoint):
        return sum(path == endpoint for path, _ in self.calls)

    def chats(self):
        return [data for endpoint, data in self.calls if endpoint == '/api/chat']


class TranslationSessionTests(unittest.TestCase):
    def setUp(self):
        self.server = OllamaFixture()
        self.settings = {'translation_device': 'gpu'}
        self.options = {'source_language': 'en'}
        self.rows = [dict(id=str(i), text=text, start=i*4, end=i*4+3) for i,text in enumerate(
            ('I locked the valve.', 'The room holds 27 batteries.', 'Never open the north gate.'))]
        for fixture in (patch.object(providers, 'ollama_request', side_effect=self.server.request),
                        patch('dubbing.ollama_session.listener_identity', side_effect=lambda _: self.server.generation)):
            fixture.start()
            self.addCleanup(fixture.stop)

    def make_session(self, *, private=False):
        return TranslationSession(self.settings, self.options, exclusive_guard=(lambda: True) if private else None)

    def translate(self, session=None, **kwargs):
        translator = providers.OllamaTranslator(self.settings)
        translator.session = session
        return translator.translate(self.rows, self.options, lambda *_: None, **kwargs)

    def test_empty_lazy_session_and_full_cache_have_no_traffic(self):
        session = self.make_session(private=True)
        existing = {row['id']: 'Dịch đã lưu.' for row in self.rows}
        self.assertEqual(self.translate(session, existing=existing), existing)
        session.close()
        self.assertEqual(self.server.calls, [])

    def test_private_owner_unloads_once_after_multiple_borrowed_calls(self):
        session = self.make_session(private=True)
        receipts = []
        trace = perf_trace.Trace()
        with perf_trace.capture(trace):
            for row in self.rows:
                self.translate(session, target_id=row['id'], on_batch=receipts.append)
                self.assertEqual(self.server.count('/api/generate'), 0)
            session.close()
            session.close()
        self.assertEqual([list(record) for record in receipts], [['0'], ['1'], ['2']])
        self.assertEqual(self.server.count('/api/tags'), 5)  # Initial, three checks, release check.
        self.assertEqual(self.server.count('/api/generate'), 1)
        self.assertEqual(trace.counters['translation.session_reuse'], 2)
        self.assertEqual(trace.counters['translation.session_close'], 1)
        with self.assertRaisesRegex(RuntimeError, 'đã đóng'):
            self.translate(session, target_id='0')

    def test_shared_daemon_managed_flag_and_preexisting_model_keep_residency(self):
        self.settings['ollama_owned'] = True
        shared = self.make_session()
        self.translate(shared)
        shared.close()
        self.assertEqual([chat['keep_alive'] for chat in self.server.chats()], ['10s']*3)
        self.assertTrue(self.server.resident)
        guarded = self.make_session(private=True)
        self.translate(guarded, target_id='0')
        guarded.close()
        self.assertTrue(self.server.resident)
        self.assertEqual(self.server.count('/api/generate'), 0)

    def test_standalone_preserves_payload_and_uses_no_shared_unload(self):
        reference = self.translate(target_id='0', existing={'1': 'Có hai mươi bảy cục pin.'})
        previous = self.server.chats()[-1]
        self.server.resident = False
        inside = self.make_session(private=True)
        result = self.translate(inside, target_id='0', existing={'1': 'Có hai mươi bảy cục pin.'})
        inside.close()
        self.assertEqual(reference, result)
        self.assertEqual(previous, self.server.chats()[-1])
        self.assertEqual(self.server.count('/api/generate'), 1)

    def test_scope_preserves_dynamic_runner_options_and_cue_order(self):
        self.rows[1]['text'] = 'The room holds 27 batteries. ' + 'Check the maintenance shelf first. ' * 30
        session = self.make_session(private=True)
        receipts = []
        self.translate(session, on_batch=receipts.append)
        session.close()
        chats = self.server.chats()
        self.assertEqual([chat['options']['num_ctx'] for chat in chats], [2048, 4096, 2048])
        self.assertEqual([chat['options']['num_predict'] for chat in chats], [512, 1079, 512])
        self.assertEqual([list(batch) for batch in receipts], [['0'], ['1'], ['2']])
        self.assertTrue(all(chat['messages'][0]['content'].endswith(row['text'])
                            for chat, row in zip(chats, self.rows)))
        self.assertEqual(self.server.count('/api/generate'), 1)

    def test_alias_change_or_daemon_restart_rejects_response_before_commit(self):
        for change in ('alias','restart','config'):
            with self.subTest(change=change):
                self.server.calls.clear()
                self.server.resident = False
                self.settings['translation_device'] = 'gpu'
                self.server.digest = DIGEST
                self.server.generation = (17, 91)
                session = self.make_session(private=True)
                committed = []

                def mutate():
                    if change == 'alias':
                        self.server.digest = OTHER_DIGEST
                    elif change == 'restart':
                        self.server.generation = (18, 92)
                    else:
                        self.settings['translation_device'] = 'auto'

                self.server.on_chat = mutate
                with self.assertRaises(TranslationSessionInvalidated):
                    self.translate(session, on_batch=committed.append)
                session.close()
                self.assertEqual(committed, [])
                self.assertEqual(self.server.count('/api/chat'), 1)
                self.assertEqual(self.server.count('/api/generate'), 0)

    def test_changed_tag_after_last_commit_skips_release(self):
        session = self.make_session(private=True)
        self.translate(session, target_id='0')
        self.server.digest = OTHER_DIGEST
        session.close()
        self.assertEqual(self.server.count('/api/generate'), 0)

    def test_missing_model_refuses_chat(self):
        self.server.available = False
        with self.assertRaises(FileNotFoundError):
            self.translate(self.make_session(), target_id='0')
        self.assertEqual(self.server.count('/api/chat'), 0)

    def test_scoped_request_requires_digest_before_inference(self):
        self.server.digest = None
        with self.assertRaises(TranslationSessionInvalidated):
            self.translate(self.make_session(), target_id='0')
        self.assertEqual(self.server.count('/api/chat'), 0)

    def test_timeout_connection_refused_and_bad_json_leave_no_checkpoint_or_unload(self):
        for failure in (providers.OllamaUnavailable('timeout'), providers.OllamaUnavailable('connection refused'),
                        RuntimeError('invalid response JSON')):
            with self.subTest(failure=failure):
                self.server.calls.clear()
                self.server.resident = False

                def fail():
                    raise failure

                self.server.on_chat = fail
                committed = []
                session = self.make_session(private=True)
                with self.assertRaises(RuntimeError):
                    self.translate(session, on_batch=committed.append)
                session.close()
                self.assertEqual(self.server.count('/api/chat'), 1)
                self.assertEqual(self.server.count('/api/generate'), 0)
                self.assertEqual(committed, [])

    def test_oom_and_gpu_unavailable_preserve_errors_and_uncommitted_cue(self):
        def oom():
            raise providers.OllamaHTTPError(500, 'model requires more system memory')

        self.server.on_chat = oom
        confirmed = []
        with self.assertRaisesRegex(RuntimeError, 'không đủ bộ nhớ'):
            self.translate(self.make_session(), on_batch=confirmed.append)
        self.assertEqual(confirmed, [])
        self.server.on_chat = None
        self.server.vram = 0
        with self.assertRaisesRegex(RuntimeError, 'không xác nhận model chạy trên GPU'):
            self.translate(self.make_session(), on_batch=confirmed.append)
        self.assertEqual(confirmed, [])
        for mode in ('cpu','auto'):
            self.settings['translation_device'] = mode
            self.translate(self.make_session(), target_id='0', on_batch=confirmed.append)
            self.assertEqual('num_gpu' in self.server.chats()[-1]['options'], mode=='cpu')
        self.assertEqual(len(confirmed), 2)

    def test_client_cancellation_does_not_prove_the_daemon_stopped(self):
        def cancelled():
            raise Cancelled('client stopped waiting')

        session = self.make_session(private=True)
        self.server.on_chat = cancelled
        saved = []
        with self.assertRaisesRegex(Cancelled, 'client stopped waiting'):
            self.translate(session, on_batch=saved.append)
        session.close()
        self.assertEqual(saved, [])
        self.assertEqual(self.server.count('/api/chat'), 1)
        self.assertEqual(self.server.count('/api/generate'), 0)

    def test_release_failure_does_not_mask_pause_or_repeat_cleanup(self):
        session = self.make_session(private=True)
        self.server.release_error = RuntimeError('failed release')
        trace = perf_trace.Trace()

        def paused(_):
            raise Paused('commit complete')

        with perf_trace.capture(trace), self.assertRaisesRegex(Paused, 'commit complete'):
            try:
                self.translate(session, on_batch=paused)
            finally:
                session.close()
                session.close()
        self.assertEqual(trace.counters['translation.session_release_error'], 1)
        self.assertEqual(self.server.count('/api/chat'), 1)

    def test_invalid_generation_can_keep_diagnostic_receipt_under_verified_identity(self):
        self.server.on_chat = lambda: {'model': MODEL, 'done': False, 'message': {'content':'Nội dung một phần.'}}
        session = self.make_session()
        result = self.translate(session, target_id='0')
        session.close()
        self.assertEqual(result['0'], 'Nội dung một phần.')
        self.assertIn('0', result.issues)
        self.assertEqual(self.server.count('/api/chat'), 1)


class TranslationHandoffTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.engine, self.fixture = fixture.engine, fixture
        self.identity = fixture.create(new_project=True)['id']
        self.server = OllamaFixture()
        for override in (patch.object(providers,'OllamaTranslator',REAL_TRANSLATOR),
                         patch.object(providers,'translation_identity',REAL_IDENTITY),
                         patch.object(providers,'ollama_request',side_effect=self.server.request),
                         patch('dubbing.ollama_session.listener_identity',side_effect=lambda _:self.server.generation)):
            override.start()
            self.addCleanup(override.stop)
        self.engine._translation_process_guard = lambda: True

    def warning_fixture(self):
        self.engine.dispatch({'action':'run','job_id':self.identity,'stop_after':'transcribe'})
        job = self.engine.jobs.load(self.identity)
        job['options']['auto_resolve_warnings'] = True
        job['settings'].update(ollama_model=MODEL, translation_device='gpu')
        for row in job['segments']:
            row.update(translation='Bản dịch cũ.', translation_generation_issue='Cần rà soát phản hồi trước.')
        return job

    def resolve_inputs(self, job):
        with self.engine.working(job):
            self.engine._begin_warning_resolution(job)
            self.engine._repair_warning_inputs(job)
            job['status'] = 'ready'

    def test_f13_manual_translation_and_confirmed_take_keep_zero_validated_session_traffic(self):
        from dubbing.manual_audio import manual_take_status, select_manual_take
        from dubbing.spoken import spoken_input
        from test_workflow import tone

        job = self.warning_fixture()
        manual, take = job['segments']
        manual['translation_manual'] = True
        recording = self.engine.jobs.directory(job['id'])/'05-voice'/'confirmed.wav'
        tone(recording, .15)
        select_manual_take(take, job['options'], recording, spoken_input(take, job['options']))
        self.engine.measure_segment_audio(take)
        self.assertEqual(manual_take_status(take, job['options']), 'confirmed')
        saved = [(item['translation'], item.get('audio_path')) for item in job['segments']]
        self.resolve_inputs(job)
        self.assertEqual(saved, [(item['translation'], item.get('audio_path')) for item in job['segments']])
        self.assertEqual(self.server.calls, [])
        findings = [(item['segment_id'], item['status']) for item in job['warning_resolution']['items']
                    if item['code'] == 'translation_generation']
        self.assertEqual(findings, [(manual['id'], 'unresolved'), (take['id'], 'unresolved')])

    def test_f13_recheck_revision_still_precedes_verified_candidate_commit(self):
        job = self.warning_fixture()
        first, second = job['segments']
        second['translation_manual'] = True

        def edit_after_request():
            job['revision'] += 1
            first.update(translation='Văn bản người dùng vừa nhập.', translation_manual=True)

        self.server.on_chat = edit_after_request
        self.resolve_inputs(job)
        self.assertEqual(self.server.count('/api/chat'), 1)
        self.assertEqual(first['translation'], 'Văn bản người dùng vừa nhập.')
        self.assertNotIn('translation_responses', job['artifacts'])
        self.assertTrue(first['translation_generation_issue'])

    def test_pause_resume_new_session_preserves_only_previously_committed_cue(self):
        job = self.warning_fixture()
        marker = self.fixture.root/'pause-after-hymt-chat'
        self.engine.pause_path = marker
        self.server.on_chat = marker.touch
        self.resolve_inputs(job)
        self.assertEqual(job['status'], 'paused')
        self.assertEqual(self.server.count('/api/chat'), 1)
        self.assertEqual(self.server.count('/api/generate'), 1)
        marker.unlink()
        self.server.on_chat = None
        reopened = self.engine.jobs.load(job['id'])
        self.assertEqual(reopened['segments'][0]['translation'], 'Tôi đã khóa van.')
        self.assertEqual(reopened['segments'][1]['translation'], 'Bản dịch cũ.')
        self.resolve_inputs(reopened)
        self.assertEqual(self.server.count('/api/chat'), 2)
        self.assertEqual(self.server.count('/api/generate'), 2)
        self.assertEqual(reopened['segments'][1]['translation'], 'Tôi đã khóa van.')

    def test_warning_group_opt_in_shares_model_and_rollback_closes_per_cue(self):
        original = self.warning_fixture()
        for selector, unloads in [('1',1), ('0',2), (None,2)]:
            with self.subTest(selector=selector):
                job = copy.deepcopy(original)
                self.server.calls.clear()
                with patch.dict(os.environ):
                    if selector is None:
                        os.environ.pop('AIVD_HYMT_SESSION_REUSE', None)
                    else:
                        os.environ['AIVD_HYMT_SESSION_REUSE'] = selector
                    self.resolve_inputs(job)
                self.assertEqual(self.server.count('/api/chat'), 2)
                self.assertEqual(self.server.count('/api/generate'), unloads)
                self.assertEqual([row['translation'] for row in job['segments']], ['Tôi đã khóa van.']*2)

    def test_named_entity_fixture_demonstrates_shared_rollback_can_stay_warm(self):
        original = self.warning_fixture()
        first, second = original['segments']
        first['text'] = 'The nurse will open the door.'
        second['text'] = 'Doctor Lin will not ship 27 batteries to Da Nang on Friday.'
        payloads = []
        outcomes = []
        for exclusive in (True, False):
            with self.subTest(exclusive=exclusive):
                job = copy.deepcopy(original)
                self.server.calls.clear()
                self.server.resident = False
                self.engine._translation_process_guard = (lambda: True) if exclusive else None

                def reply():
                    if len(self.server.chats()) == 1:
                        text = 'Y tá sẽ mở cửa.'
                    else:
                        name = 'Lin' if self.server.count('/api/generate') else 'Lý'
                        text = f'Bác sĩ {name} sẽ không gửi 27 cục pin đến Đà Nẵng vào thứ Sáu.'
                    return {'model': MODEL, 'done': True, 'done_reason': 'stop', 'message': {'content': text}}

                self.server.on_chat = reply
                with patch.dict(os.environ, {'AIVD_HYMT_SESSION_REUSE': '0'}):
                    self.resolve_inputs(job)
                payloads.append(self.server.chats()[-1])
                outcomes.append(job['segments'][1]['translation'])
                self.assertEqual(self.server.count('/api/generate'), 2 if exclusive else 0)
        self.assertEqual([payload['keep_alive'] for payload in payloads], ['45s', '10s'])
        self.assertEqual(dict(payloads[0], keep_alive='10s'), payloads[1])
        self.assertIn('Bác sĩ Lin', outcomes[0])
        self.assertIn('Bác sĩ Lý', outcomes[1])

    def test_asr_cleanup_before_hy_mt_and_private_release_before_synthesis(self):
        job = self.engine.jobs.load(self.identity)
        job['settings'].update(ollama_model=MODEL, translation_device='gpu')
        self.engine.jobs.save(job)
        events = []
        original = self.engine.stage_transcribe

        def transcribe(*args, **kwargs):
            original(*args, **kwargs)
            events.append('whisper-inference')
            self.engine._whisper_session = SimpleNamespace(close=lambda: events.append('whisper-close'))

        def chat():
            self.assertEqual(events[:2], ['whisper-inference','whisper-close'])
            events.append('translate')

        def synthesize(*_args, **_kwargs):
            self.assertIsNone(self.engine._translation_session)
            self.assertEqual(self.server.count('/api/generate'), 1)
            self.assertFalse(self.server.resident)
            events.append('tts-boundary')
            raise Paused('Phép thử dừng trước khi nạp TTS.')

        self.server.on_chat = chat
        with patch.object(self.engine, 'stage_transcribe', side_effect=transcribe), \
             patch.object(self.engine, 'stage_synthesize', side_effect=synthesize):
            result = self.engine.dispatch({'action':'run','job_id':self.identity,'stop_after':'synthesize'})
        self.assertEqual(result['status'], 'paused')
        self.assertEqual(events, ['whisper-inference','whisper-close','translate','translate','tts-boundary'])

    def test_rollback_reopen_reuses_existing_receipts_and_shared_model_stays_resident(self):
        self.engine.dispatch({'action':'run','job_id':self.identity,'stop_after':'transcribe'})
        job = self.engine.jobs.load(self.identity)
        job['settings'].update(ollama_model=MODEL, translation_device='gpu')
        self.engine.jobs.save(job)
        self.engine.dispatch({'action':'run','job_id':self.identity,'stop_after':'translate'})
        saved = self.engine.jobs.load(self.identity)
        before = self.server.count('/api/chat')
        self.engine._translation_process_guard = None
        with patch.dict(os.environ, {'AIVD_HYMT_SESSION_REUSE':'0'}):
            result = self.engine.dispatch({'action':'run','job_id':self.identity,'stop_after':'translate'})
        self.assertEqual([row['translation'] for row in saved['segments']],
                         [row['translation'] for row in result['segments']])
        self.assertEqual(self.server.count('/api/chat'), before)
        self.assertEqual(self.server.count('/api/generate'), 1)
