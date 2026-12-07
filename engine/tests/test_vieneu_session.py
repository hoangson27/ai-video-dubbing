"""VieNeu CPU ownership and audio checkpoint contracts with no live model."""

import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import test_projects
from dubbing import providers
from dubbing.pipeline import Cancelled, job_options
from dubbing.vieneu_session import VieNeuCpuSession
from test_workflow import tone


class VieNeuSessionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.settings = {'tts_device': 'cpu'}
        self.session = VieNeuCpuSession(self.settings, self.root, Mock())
        self.addCleanup(self.session.close)
        self.factory = Mock(side_effect=lambda *_: Mock())
        patcher = patch.object(providers, 'VieNeuSpeech', self.factory)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_lazy_reuse_preserves_per_call_voice_and_releases_only_once(self):
        first = self.session.borrow('same-tts-key')
        self.factory.assert_not_called()
        output = self.root/'test.wav'
        first.synthesize('Mời vào phòng.', 'Hải Đăng', output)
        sdk = self.session._speech
        second = self.session.borrow('same-tts-key')
        second.synthesize('Tôi sẽ đóng cửa.', 'Bình An', output)
        self.factory.assert_called_once()
        self.assertEqual([call.args[1] for call in sdk.synthesize.call_args_list], ['Hải Đăng', 'Bình An'])
        sdk.close.assert_not_called()
        self.session.close()
        self.session.close()
        sdk.close.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, 'đã đóng'):
            second.synthesize('Tôi sẽ đóng cửa.', 'Bình An', output)

    def test_weight_and_codec_identity_changes_release_before_next_inference(self):
        output = self.root/'test.wav'
        session = self.session.borrow('tts-key-1')
        session.synthesize('Mời vào phòng.', '', output)
        first = session._speech
        session.borrow('tts-key-2')
        first.close.assert_called_once()
        session.synthesize('Mời vào phòng.', '', output)
        second = session._speech
        cache = self.root/'models'/'vieneu'/'hub'/('models--' + providers.ONNX_CODEC_REPO.replace('/', '--'))
        (cache/'refs').mkdir(parents=True)
        (cache/'refs/main').write_text('a'*40, encoding='utf-8')
        session.borrow('tts-key-2')
        second.close.assert_called_once()
        self.assertEqual(self.factory.call_count, 2)

    def test_failed_init_and_failed_inference_leave_a_retryable_owner(self):
        first, second = Mock(), Mock()
        first.synthesize.side_effect = OSError('cannot write WAV')
        first.close.side_effect = RuntimeError('close also failed')
        self.factory.side_effect = (RuntimeError('cannot initialize'), first, second)
        session = self.session.borrow('same-tts-key')
        output = self.root/'test.wav'
        with self.assertRaisesRegex(RuntimeError, 'cannot initialize'):
            session.synthesize('Mời vào phòng.', '', output)
        with self.assertRaisesRegex(OSError, 'cannot write WAV'):
            session.synthesize('Mời vào phòng.', '', output)
        first.close.assert_called_once()
        session.synthesize('Mời vào phòng.', '', output)
        second.synthesize.assert_called_once_with('Mời vào phòng.', '', output)


class VieNeuEngineTests(unittest.TestCase):
    candidates = ('Xin mời tất cả quý vị bước vào bên trong căn phòng này ngay.', 'Xin mời vào phòng.')

    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.engine.settings.update(tts_device='cpu')
        self.events = []
        events = self.events
        durations = {self.candidates[0]: 2.8, self.candidates[1]: .9}

        class Speech:
            def __init__(self, *_):
                events.append(('open', self))

            def synthesize(self, text, voice, destination):
                events.append(('infer', self, text, voice))
                tone(destination, durations.get(text, 3.2 if 'tất cả' in text else .9))

            def close(self):
                events.append(('close', self))

        for manager in (patch.object(providers, 'VieNeuSpeech', Speech),
                        patch.dict(os.environ, {'AIVD_VIENEU_SESSION_REUSE': '1'})):
            manager.start()
            self.addCleanup(manager.stop)

    def make_job(self, *, overflow=False):
        options = job_options({'source_language':'en', 'voice':'Hải Đăng', 'fit_speech_to_cues':overflow,
                               'auto_resolve_warnings':overflow})
        job = self.engine.jobs.create(self.fixture.source, options, settings=self.engine.settings, new_project=True)
        job.update(segments=[dict(id='1', start=0., end=.6 if overflow else 2.1, text='Please come inside.',
                                 translation=('Xin mời tất cả quý vị bước vào bên trong căn phòng này ngay bây giờ.'
                                              if overflow else 'Xin mời vào phòng.')),
                             dict(id='2', start=2.6, end=8., text='I will shut the door.', translation='Tôi sẽ đóng cửa.')],
                   metadata={'duration':10.})
        self.engine.jobs.save(job)
        return job

    def test_rejected_trial_then_selected_trial_shares_owner_and_reopen_reuses_audio(self):
        model = providers.OLLAMA_DEFAULT_MODEL
        job = self.make_job(overflow=True)
        retained = []
        queue = iter(self.candidates)

        def ollama(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [{'name':model, 'size':1, 'digest':'fixture'}]}
            self.assertEqual(endpoint, '/api/chat')
            first_audio = Path(job['segments'][0]['audio_path'])
            retained.append((first_audio, first_audio.read_bytes(), job['segments'][0].get('speech_override')))
            return {'done':True, 'done_reason':'stop', 'message':{'content':next(queue)}}

        with patch.object(providers, 'translation_identity', return_value={'model':model}), \
                patch.object(providers, 'ollama_request', side_effect=ollama):
            with self.engine.working(job):
                self.engine.resolve_warnings(job, {})
                self.assertIsNotNone(self.engine._vieneu_session)
        self.assertEqual(job['status'], 'ready')
        self.assertEqual(job['stages']['align']['status'], 'ready')
        self.assertEqual(job['warning_resolution']['attempts']['shorten:1']['count'], 2)
        self.assertEqual(retained[0], retained[1])
        fitted = job['segments'][0]
        self.assertEqual(fitted['speech_override']['text'], self.candidates[1])
        self.assertEqual(fitted['audio_measurement']['frames'], round(.9*48000))
        self.assertFalse(list(self.fixture.root.rglob('.timing-candidate-*')))
        self.assertEqual([event[0] for event in self.events], ['open','infer','infer','infer','infer','close'])
        self.assertIsNone(self.engine._vieneu_session)
        audio = Path(fitted['audio_path']).read_bytes()
        reopened = self.engine.jobs.load(job['id'])
        with patch.dict(os.environ, {'AIVD_VIENEU_SESSION_REUSE':'0'}), self.engine.working(reopened):
            self.engine.stage_synthesize(reopened)
            reopened['status'] = 'ready'
        self.assertEqual(Path(reopened['segments'][0]['audio_path']).read_bytes(), audio)
        self.assertEqual([event[0] for event in self.events].count('infer'), 4)

    def test_pause_resume_cancel_and_independent_requests_do_not_share_owner(self):
        job = self.make_job()
        pause = self.fixture.root/'pause'
        self.engine.pause_path = pause
        file = self.engine.speech_file

        def write_and_pause(*args, **kwargs):
            result = file(*args, **kwargs)
            pause.touch()
            return result

        with patch.object(self.engine, 'speech_file', side_effect=write_and_pause), self.engine.working(job):
            self.engine.stage_synthesize(job)
        self.assertEqual(job['status'], 'paused')
        self.assertTrue(job['segments'][0]['audio_path'])
        self.assertFalse(job['segments'][1].get('audio_path'))
        self.assertIsNone(self.engine._vieneu_session)
        pause.unlink()
        resumed = self.engine.jobs.load(job['id'])
        with self.engine.working(resumed):
            self.engine.stage_synthesize(resumed)
            resumed['status'] = 'ready'
        opens = [event[1] for event in self.events if event[0]=='open']
        self.assertEqual(len(opens), 2)
        self.assertIsNot(opens[0], opens[1])
        self.assertEqual([event[0] for event in self.events], ['open','infer','close','open','infer','close'])
        with wave.open(resumed['segments'][0]['audio_path'], 'rb') as audio:
            self.assertEqual((audio.getnchannels(), audio.getframerate()), (1,48000))
        with self.assertRaises(Cancelled), self.engine.working(resumed):
            speech = self.engine.speech_provider(self.engine.tts_key())
            speech.synthesize('Xin mời vào phòng.', '', self.fixture.root/'cancel.wav')
            raise Cancelled('Cancel between passes.')
        self.assertIsNone(self.engine._vieneu_session)
        self.assertEqual(self.events[-1][0], 'close')

    def test_gpu_auto_and_rollback_stay_per_pass(self):
        job = self.make_job()
        for mode, selector in (('cpu','0'), ('auto','1'), ('gpu','1')):
            with self.subTest(mode=mode), patch.dict(os.environ, {'AIVD_VIENEU_SESSION_REUSE':selector}):
                job['settings']['tts_device'] = mode
                with self.engine.working(job):
                    key = self.engine.tts_key()
                    self.assertIsNot(self.engine.speech_provider(key), self.engine.speech_provider(key))
                    self.assertIsNone(self.engine._vieneu_session)
                    job['status'] = 'ready'

    def test_voice_speed_and_spoken_text_refresh_wavs_without_reloading_model(self):
        job = self.make_job()
        retime = self.engine.media.retime
        with patch.object(self.engine.media, 'retime', wraps=retime) as timed, self.engine.working(job):
            self.engine.stage_synthesize(job)
            first_keys = [row['audio_key'] for row in job['segments']]
            job['options'].update(voice='Mai Anh', speed=1.1)
            job['segments'][1]['translation'] = 'Tôi sẽ khóa cửa.'
            self.engine.stage_synthesize(job)
            job['status'] = 'ready'
        self.assertNotEqual([row['audio_key'] for row in job['segments']], first_keys)
        inferred = [(event[2], event[3]) for event in self.events if event[0] == 'infer']
        self.assertEqual(inferred, [('Xin mời vào phòng.', 'Hải Đăng'), ('Tôi sẽ đóng cửa.', 'Hải Đăng'),
                                    ('Xin mời vào phòng.', 'Mai Anh'), ('Tôi sẽ khóa cửa.', 'Mai Anh')])
        self.assertEqual([call.args[2] for call in timed.call_args_list], [1., 1., 1.1, 1.1])
        self.assertEqual([event[0] for event in self.events].count('open'), 1)

    def test_confirmed_manual_source_translation_and_take_do_not_load_model(self):
        from dubbing.manual_audio import select_manual_take
        from dubbing.spoken import spoken_input

        job = self.make_job()
        saved = []
        for row in job['segments']:
            row.update(source_manual=True, translation_manual=True)
            take = self.engine.jobs.directory(job['id'])/'05-voice'/f'manual-{row["id"]}.wav'
            tone(take, .2)
            select_manual_take(row, job['options'], take, spoken_input(row, job['options']))
            self.engine.measure_segment_audio(row)
            saved.append((take, take.read_bytes(), row['text'], row['translation']))
        with self.engine.working(job):
            self.engine.stage_synthesize(job)
            job['status'] = 'ready'
        self.assertFalse(self.events)
        self.assertEqual([(Path(row['audio_path']), Path(row['audio_path']).read_bytes(), row['text'], row['translation'])
                          for row in job['segments']], saved)
