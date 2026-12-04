import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing.jobs import read_json, write_json
from dubbing.manual_audio import select_manual_take
from dubbing.pipeline import Engine
from dubbing.pipeline import Cancelled
from test_workflow import tone


class PresentationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        source = self.root / 'source.mp4'
        source.write_bytes(b'unchanged source fixture')
        self.engine = Engine(self.root / 'data', {}, None, lambda _: None)
        self.project = self.engine.dispatch({'action': 'create_project', 'source': str(source), 'options': {'fit_speech_to_cues': False}})

    def job(self):
        job = self.engine.jobs.load(self.project['id'])
        job['metadata'] = {'duration': 20, 'width': 320, 'height': 180, 'video_start': 0,
                           'audio_tracks': [{'index': 1}], 'video_index': 0, 'fps': 10,
                           'codec': 'h264', 'video_frames': 200}
        for stage, record in job['stages'].items():
            record.update(status='ready', key='old-' + stage)
        # Presentation tests reuse a real human recording and the production
        # alignment receipt, so publishing exercises the actual timing gate.
        job['options']['source_language'] = 'vi'
        voice = Path(self.project['directory']) / '05-voice' / 'manual.wav'
        tone(voice, .3)
        row = {'id': 'cue', 'start': 0., 'end': 1., 'text': 'Xin chào.',
               'translation': 'Xin chào.', 'translation_manual': True}
        select_manual_take(row, job['options'], voice, 'Xin chào.')
        job['segments'] = [row]
        self.engine.align_speech(job)
        job['stages']['probe']['key'] = self.engine.stage_key(job, 'probe')
        job['stages']['synthesize']['manual'] = True
        job['stages']['align']['key'] = self.engine.stage_key(job, 'align')
        job['output'] = str(Path(self.project['directory']) / '07-output' / 'old.mp4')
        return job

    def test_new_and_old_project_defaults_are_readonly(self):
        self.assertEqual(self.project.get('presentation', {}).get('audio'),
                         {'original_volume': 100, 'dubbed_volume': 100})
        manifest = Path(self.project['directory']) / 'project.json'
        raw = read_json(manifest)
        raw.pop('presentation', None)
        write_json(manifest, raw)
        before = manifest.read_bytes()
        result = self.engine.dispatch({'action': 'get_job', 'job_id': self.project['id']})
        self.assertEqual(result.get('presentation', {}).get('audio'),
                         {'original_volume': 100, 'dubbed_volume': 100})
        self.assertFalse(result['presentation']['subtitles']['enabled'])
        self.assertEqual(manifest.read_bytes(), before)

    def test_presentation_edit_only_invalidates_mux_and_preserves_other_drafts(self):
        job = self.job()
        job['artifacts']['presentation_preview'] = 'old-preview.mp4'
        stages = copy.deepcopy(job['stages'])
        self.engine.update_project(job, {'presentation': {'audio': {'original_volume': 80, 'dubbed_volume': 90}}})
        self.assertEqual(job.get('presentation', {}).get('audio'),
                         {'original_volume': 80, 'dubbed_volume': 90})
        self.assertEqual({k:v for k,v in job['stages'].items() if k != 'mux'},
                         {k:v for k,v in stages.items() if k != 'mux'})
        self.assertEqual(job['stages']['mux']['status'], 'stale')
        self.assertIsNone(job['output'])
        self.assertNotIn('presentation_preview', job['artifacts'])
        self.engine.update_project(job, {'presentation': {'subtitles': {'enabled': True, 'font_size': 64}}})
        self.assertEqual(job['presentation']['audio']['original_volume'], 80)
        self.assertTrue(job['presentation']['subtitles']['enabled'])

    def test_invalid_presentation_is_rejected_before_other_configuration_changes(self):
        job = self.job()
        before = copy.deepcopy(job)
        with self.assertRaises(ValueError):
            self.engine.update_project(job, {'options': {'speed': 1.1}, 'settings': {'asr_device': 'cpu'},
                                             'presentation': {'audio': {'original_volume': 101}}})
        self.assertEqual(job, before)

    def test_mux_cache_depends_on_presentation_but_alignment_does_not(self):
        job = self.job()
        before_mux = self.engine.stage_key(job, 'mux')
        before_align = self.engine.stage_key(job, 'align')
        job['presentation'] = {'audio': {'original_volume': 80, 'dubbed_volume': 90}}
        self.assertNotEqual(self.engine.stage_key(job, 'mux'), before_mux)
        self.assertEqual(self.engine.stage_key(job, 'align'), before_align)

    def test_alignment_preference_persists_and_invalidates_only_alignment_and_export(self):
        job = self.job()
        prior = copy.deepcopy(job['stages'])
        alignment_key = self.engine.stage_key(job, 'align')
        self.engine.jobs.save(job)

        self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'fit_speech_to_cues': True}})
        enabled = self.engine.jobs.load(job['id'])
        self.assertTrue(enabled['options']['fit_speech_to_cues'])
        self.assertNotEqual(self.engine.stage_key(enabled, 'align'), alignment_key)
        for stage in ('probe', 'extract', 'transcribe', 'translate', 'synthesize'):
            self.assertEqual(enabled['stages'][stage], prior[stage])
        for stage in ('align', 'mux'):
            self.assertEqual(enabled['stages'][stage]['status'], 'stale')

        disabled = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'fit_speech_to_cues': False}})
        self.assertFalse(disabled['options'].get('fit_speech_to_cues', False))
        self.assertEqual(self.engine.stage_key(self.engine.jobs.load(job['id']), 'align'), alignment_key)

    def test_preview_uses_unsaved_levels_without_changing_saved_settings(self):
        job = self.job()
        self.engine.jobs.save(job)
        calls = []
        def compose(source, metadata, audio, destination, **kwargs):
            calls.append(kwargs)
            Path(destination).write_bytes(b'preview fixture')
        with patch.object(self.engine.media, 'mux', side_effect=compose), \
                patch.object(self.engine, 'voices_valid', return_value=True):
            result = self.engine.dispatch({'action': 'preview_presentation', 'job_id': job['id'], 'start': 5,
                                           'presentation': {'audio': {'original_volume': 80, 'dubbed_volume': 90}}})
        self.assertEqual(calls[0]['start'], 5)
        self.assertEqual(calls[0]['duration'], 10)
        self.assertEqual(calls[0]['presentation']['audio']['original_volume'], 80)
        self.assertEqual(result['presentation']['audio']['original_volume'], 100)
        self.assertTrue(Path(result['artifacts']['presentation_preview']).is_file())
        self.assertNotIn('timing', result)

    def test_alignment_comparison_uses_previous_and_current_audio_at_the_same_start(self):
        job = self.job()
        aligned = Path(self.project['directory']) / '06-aligned'
        previous = aligned / 'previous.wav'
        tone(previous, job['metadata']['duration'])
        job['artifacts']['dubbed'] = str(previous)
        # A legacy complete PCM mix remains available as historical audio;
        # only a newly aligned current mix needs the new timing receipt.
        job.pop('alignment_receipt')
        job['stages']['probe']['key'] = self.engine.stage_key(job, 'probe')
        job['stages']['synthesize']['manual'] = True
        job['stages']['align']['key'] = self.engine.stage_key(job, 'align')
        self.engine.jobs.save(job)
        with patch.object(self.engine, 'voices_valid', return_value=True):
            self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'fit_speech_to_cues': True}})

        calls = []
        def compose(source, metadata, audio, destination, **kwargs):
            calls.append((audio, kwargs['start'], kwargs['presentation']['audio']['dubbed_volume']))
            Path(destination).write_bytes(audio.read_bytes())

        request = {'action': 'preview_presentation', 'job_id': job['id'], 'start': 4,
                   'presentation': {'audio': {'dubbed_volume': 80}}}
        with patch.object(self.engine.media, 'mux', side_effect=compose), patch.object(self.engine, 'voices_valid', return_value=True):
            before = self.engine.dispatch({**request, 'alignment': 'before'})
            self.assertEqual(before['stages']['align']['status'], 'stale')
            aligned_job = self.engine.dispatch({'action': 'run_stage', 'stage': 'align', 'job_id': job['id']})
            after = self.engine.dispatch(request)
        self.assertEqual(calls, [(previous.resolve(), 4, 80), (Path(aligned_job['artifacts']['dubbed']).resolve(), 4, 80)])
        self.assertNotEqual(before['artifacts']['presentation_preview'], after['artifacts']['presentation_preview'])

        edited = self.engine.dispatch({'action': 'update_project', 'job_id': job['id'], 'options': {'glossary': 'new text'}})
        self.assertFalse(edited['artifacts'].get('alignment_before'))

    def test_mkv_export_preserves_cancellation_instead_of_reporting_failure(self):
        job = self.job()
        self.engine.settings['output_format'] = 'mkv'
        marker = self.root / 'cancel-marker'
        self.engine.cancel_path = marker
        def cancel(*args, **kwargs):
            marker.touch()
            raise Cancelled('cancel fixture')
        with patch.object(self.engine.media, 'mux', side_effect=cancel), self.assertRaises(Cancelled):
            self.engine.publish(job, Path(job['source']), job['metadata'], Path(job['artifacts']['dubbed']), False)

    def test_export_of_valid_aligned_audio_does_not_revisit_ai_stages(self):
        job = self.job()
        dubbed = Path(job['artifacts']['dubbed'])
        job['stages']['translate'].update(manual=True)
        translation = Path(self.project['directory']) / '04-translation' / 'translation.json'
        write_json(translation, {'segments': job['segments']})
        job['artifacts']['translation'] = str(translation)
        job['stages']['probe']['key'] = self.engine.stage_key(job, 'probe')
        job['stages']['align']['key'] = self.engine.stage_key(job, 'align')
        self.engine.job = job
        def compose(source, metadata, audio, destination, **kwargs):
            Path(destination).write_bytes(Path(audio).read_bytes())
        with patch.object(self.engine, 'voices_valid', return_value=True), \
             patch.object(self.engine, 'tts_key', side_effect=AssertionError('Export must reuse aligned audio')), \
             patch.object(self.engine.media, 'mux', side_effect=compose):
            self.engine.export(job)
        self.assertEqual(Path(job['output']).read_bytes(), dubbed.read_bytes())

    def test_cleanup_removes_only_owned_presentation_scratch(self):
        job = self.job()
        folder = Path(self.project['directory'])
        staged = folder / '07-output' / '.presentation-abcd1234'
        staged.mkdir()
        (staged / 'output.mp4').write_bytes(b'incomplete')
        untouched = folder / '07-output' / '.presentation-user-notes'
        untouched.mkdir()
        (untouched / 'notes.txt').write_text('keep')
        captions = folder / '07-output' / f".dub-{job['id']}-{'a' * 32}.ass"
        captions.write_text('partial captions')
        preview = folder / '06-aligned' / f".presentation-preview-{'b' * 32}.part.mp4"
        preview.write_bytes(b'incomplete preview')
        self.engine.jobs.clean(job)
        self.assertFalse(staged.exists())
        self.assertFalse(captions.exists())
        self.assertFalse(preview.exists())
        self.assertEqual((untouched / 'notes.txt').read_text(), 'keep')


if __name__ == '__main__':
    unittest.main()
