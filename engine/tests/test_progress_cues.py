import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from test_workflow import tone


class ProgressCueTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.events = self.fixture.events
        self.enterContext(patch.object(self.engine, 'translation_warning', return_value=None))

    def project(self, identities):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})
        job = self.engine.jobs.load(project['id'])
        job['segments'] = [
            {'id': identity, 'start': index * .1, 'end': index * .1 + .08, 'text': 'Line ' + identity}
            for index, identity in enumerate(identities)
        ]
        self.engine.jobs.save(job)
        self.events.clear()
        return job

    def test_progress_preserves_legacy_shape_and_converts_supplied_cue_id_to_string(self):
        self.engine.progress('translate', 38, 'Tiếp tục dịch 0/2 đoạn đã lưu.')
        self.engine.progress('synthesize', 60, 'Giọng đọc 1/2 đoạn.', segment_id=0)
        self.assertEqual(self.events, [
            {'type': 'progress', 'stage': 'translate', 'progress': 38,
             'message': 'Tiếp tục dịch 0/2 đoạn đã lưu.'},
            {'type': 'progress', 'stage': 'synthesize', 'progress': 60,
             'message': 'Giọng đọc 1/2 đoạn.', 'segment_id': '0'},
        ])

    def test_translation_follows_transcript_order_excludes_manual_rows_and_saves_first(self):
        job = self.project(['cue-10', 'cue-2', 'manual-tail', 'cue-1', 'saved-tail'])
        job['segments'][2].update(translation='Bản dịch thủ công', translation_manual=True)
        job['segments'][4].update(translation='', translation_stale=False)
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        self.engine.jobs.save(job)
        calls = []
        persisted = []

        def send(event):
            self.events.append(event)
            if event['type'] == 'progress' and event.get('segment_id'):
                saved = self.engine.jobs.load(job['id'])
                persisted.append((event['segment_id'], saved['stages']['translate']['completed'],
                                  [item.get('translation') for item in saved['segments']]))

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing, on_batch):
                calls.append(dict(existing))
                on_batch({'cue-2': 'Việt thứ hai', 'manual-tail': 'Không được ghi', 'cue-10': 'Việt đầu tiên'})
                on_batch({'cue-1': ''})
                return dict(existing)

        self.engine.send = send
        with patch.object(providers, 'OllamaTranslator', Translator):
            self.engine.stage_translate(job)

        progress = [event for event in self.events if event['type'] == 'progress']
        self.assertEqual(calls, [{'manual-tail': 'Bản dịch thủ công', 'saved-tail': ''}])
        self.assertEqual([event.get('segment_id') for event in progress], [None, 'cue-2', 'cue-1', None])
        self.assertEqual([event['message'] for event in progress], [
            'Tiếp tục dịch 2/5 đoạn đã lưu.', 'Đã nhận kết quả 4/5 đoạn.', 'Đã nhận kết quả 5/5 đoạn.', 'Đã nhận kết quả 5/5 đoạn.',
        ])
        self.assertEqual(persisted, [
            ('cue-2', 4, ['Việt đầu tiên', 'Việt thứ hai', 'Bản dịch thủ công', None, '']),
            ('cue-1', 5, ['Việt đầu tiên', 'Việt thứ hai', 'Bản dịch thủ công', '', '']),
        ])
        for index, event in enumerate(self.events):
            if event['type'] == 'progress' and event.get('segment_id'):
                self.assertEqual(self.events[index - 1]['type'], 'project')

    def test_forced_translation_reports_accepted_cue_when_text_is_identical(self):
        job = self.project(['first', 'last'])
        for item in job['segments']:
            item.update(translation='Bản dịch ' + item['id'], translation_stale=False)
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        calls = []

        class Translator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing, on_batch):
                calls.append(dict(existing))
                result = {item['id']: item['translation'] for item in reversed(segments)}
                on_batch(result)
                return result

        with patch.object(providers, 'OllamaTranslator', Translator):
            self.engine.stage_translate(job, force=True)
        progress = [event for event in self.events if event['type'] == 'progress']
        self.assertEqual(calls, [{}])
        self.assertEqual([event.get('segment_id') for event in progress], [None, 'last', None])
        self.assertEqual([item['translation'] for item in job['segments']], ['Bản dịch first', 'Bản dịch last'])

    def test_final_only_translation_follows_new_sparse_output_instead_of_later_cached_row(self):
        job = self.project(['pending', 'manual', 'cached'])
        job['segments'][1].update(translation='Bản dịch thủ công', translation_manual=True)
        job['segments'][2].update(translation='Bản dịch đã lưu', translation_stale=False)
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        with patch.object(providers.OllamaTranslator, 'translate', return_value={
            'cached': 'Bản dịch đã lưu', 'pending': 'Bản dịch mới', 'manual': 'Bỏ qua',
        }):
            self.engine.stage_translate(job)
        progress = [event for event in self.events if event['type'] == 'progress']
        self.assertEqual([event.get('segment_id') for event in progress], [None, 'pending'])
        self.assertEqual(progress[-1]['message'], 'Đã nhận kết quả 3/3 đoạn.')
        self.assertEqual(job['segments'][1]['translation'], 'Bản dịch thủ công')

    def test_translation_with_only_reused_rows_does_not_invent_cue(self):
        for manual in (False, True):
            with self.subTest(manual=manual):
                job = self.project(['reused'])
                text = 'Bản dịch đã lưu'
                job['segments'][0].update(translation=text, translation_manual=manual, translation_stale=False)
                job['translation_key'] = self.engine.stage_key(job, 'translate')
                result = {'reused': 'Bỏ qua' if manual else text}
                with patch.object(providers.OllamaTranslator, 'translate', return_value=result):
                    self.engine.stage_translate(job)
                progress = [event for event in self.events if event['type'] == 'progress']
                self.assertEqual(len(progress), 2)
                self.assertTrue(all('segment_id' not in event for event in progress))
                self.assertEqual(job['segments'][0]['translation'], text)

    def test_synthesis_reports_every_saved_cue_with_manual_and_cached_audio(self):
        job = self.project([f'cue-{index}' for index in range(12)])
        directory = self.engine.jobs.directory(job['id']) / '05-voice'
        self.engine.speech_cache.mkdir(parents=True, exist_ok=True)
        manual = directory / 'manual.wav'
        tone(manual, .05)
        for index, item in enumerate(job['segments']):
            item['translation'] = 'Việt ' + item['id']
            key = self.engine.segment_audio_key(item, job['options'], 'fixture-tts')
            if index == 0:
                item.update(audio_path=str(manual), audio_key='manual-take', audio_manual=True,
                            spoken_text=item['translation'])
            else:
                cached = self.engine.speech_cache / f'tts-{key}.wav'
                tone(cached, .05)
                self.engine.record_audio_cache(cached, key)
        self.engine.jobs.save(job)
        persisted = []

        def send(event):
            self.events.append(event)
            if event['type'] == 'progress':
                saved = self.engine.jobs.load(job['id'])
                completed = saved['stages']['synthesize']['completed']
                persisted.append((event.get('segment_id'), completed,
                                  Path(saved['segments'][completed - 1]['audio_path']).is_file()))

        self.engine.send = send
        with patch.object(self.engine, 'tts_key', return_value='fixture-tts'), \
                patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('Cached audio loaded TTS')), \
                patch('dubbing.stages.time.monotonic', return_value=0):
            self.engine.stage_synthesize(job)

        self.assertEqual(persisted, [(f'cue-{index}', index + 1, True) for index in range(12)])
        progress = [event for event in self.events if event['type'] == 'progress']
        self.assertEqual([event['message'] for event in progress], [f'Giọng đọc {index}/12 đoạn.' for index in range(1, 13)])
        self.assertEqual([event['progress'] for event in progress], [52 + 29 * index / 12 for index in range(1, 13)])
        self.assertEqual(sum(event['type'] == 'project' for event in self.events), 3)
        self.assertEqual(job['segments'][0]['audio_path'], str(manual))
        self.assertTrue(job['segments'][0]['audio_manual'])
        self.assertTrue(all(Path(item['audio_path']).is_relative_to(directory) for item in job['segments']))


if __name__ == '__main__':
    unittest.main()
