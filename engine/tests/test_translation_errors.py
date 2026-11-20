import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.jobs import read_json
from dubbing.pipeline import Cancelled, Paused
from test_workflow import tone


class TranslationErrorTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.engine = fixture.engine

    def translated(self, *, complete=False):
        project = self.fixture.create(new_project=True)
        request = {'action': 'run', 'job_id': project['id']}
        if not complete:
            request['stop_after'] = 'translate'
        self.engine.dispatch(request)
        return self.engine.jobs.load(project['id'])

    def test_mixed_batch_persists_foreign_output_and_preserves_transcript(self):
        project = self.fixture.create(new_project=True)
        transcript = self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})
        source_fields = [(item['id'], item['start'], item['end'], item['text']) for item in transcript['segments']]

        def translate(_translator, segments, options, emit, *, existing=None, on_batch=None):
            result = {'0': '穿著一件', '1': 'Bản dịch tiếng Việt'}
            on_batch(result)
            return result

        with patch.object(providers.OllamaTranslator, 'translate', translate):
            job = self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'translate'})
        self.assertEqual(job['stages']['translate']['status'], 'ready')
        self.assertEqual([(s['id'], s['start'], s['end'], s['text']) for s in job['segments']], source_fields)
        self.assertEqual([s['translation'] for s in job['segments']], ['穿著一件', 'Bản dịch tiếng Việt'])
        self.assertTrue(job['segments'][0]['translation_error'])
        self.assertTrue(job['segments'][0]['translation_needs_review'])
        self.assertFalse(job['segments'][1].get('translation_error'))
        artifact = read_json(Path(job['artifacts']['translation']))['segments']
        self.assertEqual(artifact[0]['translation_error'], job['segments'][0]['translation_error'])
        self.assertEqual(artifact[0]['translation'], '穿著一件')

    def test_unattempted_rows_remain_pending_when_service_stops_after_one_result(self):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})

        def fail(_translator, segments, options, emit, *, existing=None, on_batch=None):
            on_batch({'0': 'robe bleue'})
            raise providers.OllamaUnavailable('offline')

        with patch.object(providers.OllamaTranslator, 'translate', fail):
            with self.assertRaisesRegex(providers.OllamaUnavailable, 'offline'):
                self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'translate'})
        saved = self.engine.jobs.load(project['id'])
        self.assertEqual(saved['segments'][0]['translation'], 'robe bleue')
        self.assertTrue(saved['segments'][0]['translation_error'])
        self.assertFalse(saved['segments'][1].get('translation'))
        self.assertFalse(saved['segments'][1].get('translation_error'))
        self.assertFalse(saved['segments'][1].get('translation_needs_review'))

    def test_pause_cancel_and_setup_failure_do_not_label_pending_rows_as_translation_errors(self):
        for error_type in (Paused, Cancelled, providers.OllamaUnavailable, FileNotFoundError, RuntimeError):
            with self.subTest(error_type=error_type):
                project = self.fixture.create(new_project=True)
                self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})
                with patch.object(providers.OllamaTranslator, 'translate', side_effect=error_type('stopped')):
                    request = {'action': 'run_stage', 'job_id': project['id'], 'stage': 'translate'}
                    if error_type is Paused:
                        self.engine.dispatch(request)
                    else:
                        with self.assertRaises(error_type):
                            self.engine.dispatch(request)
                saved = self.engine.jobs.load(project['id'])
                self.assertTrue(all(not item.get('translation_error') for item in saved['segments']))

    def test_resuming_flagged_translation_preserves_selected_manual_recording(self):
        job = self.translated(complete=True)
        recording = self.fixture.root / 'selected-manual.wav'
        tone(recording, .2)
        self.engine.dispatch({'action': 'import_artifact', 'job_id': job['id'], 'stage': 'synthesize',
                              'segment_id': '0', 'path': str(recording)})
        job = self.engine.jobs.load(job['id'])
        item = job['segments'][0]
        selected = Path(item['audio_path'])
        original = selected.read_bytes()
        item.update(translation="vêtú d'une simple", translation_error='QA: sai nghĩa', translation_needs_review=True)
        self.engine.jobs.save(job)
        done = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        repaired = done['segments'][0]
        self.assertEqual(repaired['translation'], "vêtú d'une simple")
        self.assertEqual(repaired.get('translation_error'), 'QA: sai nghĩa')
        self.assertTrue(repaired['audio_manual'])
        self.assertEqual(repaired['audio_path'], str(selected))
        self.assertEqual(selected.read_bytes(), original)

    def test_existing_semantic_warning_is_preserved_while_missing_neighbor_is_translated(self):
        job = self.translated()
        first, second = job['segments']
        first.update(translation='Màu bao xanh', translation_error='QA: sai ý nguồn', translation_needs_review=True)
        second.update(translation=None, translation_stale=True)
        job['stages']['translate']['status'] = 'stale'
        self.engine.jobs.save(job)
        seen = []

        def translate(_translator, segments, options, emit, *, existing=None, on_batch=None):
            seen.append(dict(existing))
            on_batch({'1': 'Một câu mới'})
            return {**existing, '1': 'Một câu mới'}

        with patch.object(providers.OllamaTranslator, 'translate', translate):
            done = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        self.assertEqual(seen, [{'0': 'Màu bao xanh'}])
        self.assertEqual(done['segments'][0]['translation_error'], 'QA: sai ý nguồn')
        self.assertTrue(done['segments'][0]['translation_needs_review'])
        self.assertEqual(done['segments'][1]['translation'], 'Một câu mới')

    def test_explicit_retranslation_to_vietnamese_clears_warning(self):
        job = self.translated()
        job['segments'][0].update(translation='Màu bao xanh', translation_error='QA: sai ý nguồn', translation_needs_review=True)
        self.engine.jobs.save(job)
        changed = self.engine.dispatch({'action': 'retranslate_segment', 'job_id': job['id'], 'segment_id': '0'})
        item = changed['segments'][0]
        self.assertEqual(item['translation'], 'Việt 0')
        self.assertIsNone(item.get('translation_error'))
        self.assertFalse(item['translation_needs_review'])

    def test_foreign_output_can_be_saved_with_a_warning_by_every_translation_action(self):
        text = 'robe bleue'
        for action in ('run_stage', 'edit_segment', 'retranslate_segment', 'import_artifact'):
            with self.subTest(action=action):
                job = self.translated()
                item = job['segments'][0]
                item.update(translation=text, translation_error='Tiếng Pháp', translation_needs_review=True)
                self.engine.jobs.save(job)

                def unchanged(_translator, segments, options, emit, target_id=None, *, existing=None, on_batch=None):
                    if on_batch:
                        on_batch({'0': text})
                    return dict(existing or {}, **{'0': text})

                request = {'action': action, 'job_id': job['id'], 'segment_id': '0', 'text': text}
                if action == 'run_stage':
                    request['stage'] = 'translate'
                if action == 'import_artifact':
                    imported = self.fixture.root / 'unchanged.json'
                    imported.write_text(json.dumps([{'id': '0', 'translation': text}]), encoding='utf-8')
                    request.update(stage='translate', path=str(imported))
                with patch.object(providers.OllamaTranslator, 'translate', unchanged):
                    done = self.engine.dispatch(request)
                saved = done['segments'][0]
                self.assertEqual(saved['translation'], text)
                self.assertTrue(saved['translation_error'])
                self.assertTrue(saved['translation_needs_review'])
                self.assertEqual(done['stages']['translate']['status'], 'ready')

    def test_review_metadata_allows_ready_artifacts_and_export(self):
        job = self.translated(complete=True)
        job['segments'][0].update(translation_needs_review=True, translation_error='QA: cần kiểm tra nghĩa')
        for stage in ('translate', 'synthesize', 'align', 'mux'):
            self.assertTrue(self.engine.valid_stage(job, stage), stage)
        previous_outputs = len(job['exports'])
        self.engine.export(job)
        self.assertEqual(len(job['exports']), previous_outputs + 1)
        self.assertTrue(Path(job['output']).is_file())
        self.assertEqual(job['segments'][0]['translation_error'], 'QA: cần kiểm tra nghĩa')

    def test_synthesis_and_speech_file_reuse_selected_audio_despite_a_warning(self):
        job = self.translated(complete=True)
        item = job['segments'][0]
        item.update(translation_error='QA: cần kiểm tra nghĩa', translation_needs_review=True)
        current = Path(item['audio_path'])
        original = current.read_bytes()
        with patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('Cached speech loaded TTS')):
            self.engine.stage_synthesize(job)
        cached = self.engine.speech_file(None, item['translation'], job['options'], self.engine.tts_key(), current, segment=item)
        self.assertEqual(cached, current)
        self.assertEqual(current.read_bytes(), original)
        self.assertEqual(item['translation_error'], 'QA: cần kiểm tra nghĩa')

    def test_valid_edit_retranslation_and_import_clear_error_and_review_flag(self):
        for action in ('edit_segment', 'retranslate_segment', 'import_artifact'):
            with self.subTest(action=action):
                job = self.translated()
                job['segments'][0].update(translation='Màu bao xanh', translation_error='QA: cần sửa', translation_needs_review=True)
                self.engine.jobs.save(job)
                request = {'action': action, 'job_id': job['id'], 'segment_id': '0'}
                if action == 'edit_segment':
                    request['text'] = 'Đã duyệt nội dung'
                if action == 'import_artifact':
                    imported = self.fixture.root / 'reviewed.json'
                    imported.write_text(json.dumps([{'id': '0', 'translation': 'Đã nhập bản sửa'}]), encoding='utf-8')
                    request.update(stage='translate', path=str(imported))
                changed = self.engine.dispatch(request)
                item = changed['segments'][0]
                self.assertIsNone(item.get('translation_error'))
                self.assertFalse(item['translation_needs_review'])

    def test_source_edit_keeps_explicit_review_error(self):
        job = self.translated()
        job['segments'][0].update(translation_error='QA: cần sửa', translation_needs_review=True)
        self.engine.jobs.save(job)
        changed = self.engine.dispatch({'action': 'edit_source_segment', 'job_id': job['id'],
                                        'segment_id': '0', 'text': 'Changed source', 'start': 0.0, 'end': .4})
        self.assertEqual(changed['segments'][0]['translation_error'], 'QA: cần sửa')
        self.assertTrue(changed['segments'][0]['translation_needs_review'])


if __name__ == '__main__':
    unittest.main()
