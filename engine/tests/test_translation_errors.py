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

    def test_every_invalid_row_is_marked_and_saved_before_provider_failure(self):
        job = self.translated()
        job['segments'][0].update(translation='穿著一件', translation_stale=False)
        job['segments'][1].update(translation='Bản sửa tay', translation_manual=True, translation_needs_review=True)
        job['segments'].append({'id': '2', 'start': 1.0, 'end': 1.4, 'text': 'Bonjour',
                                'translation': 'robe bleue', 'translation_stale': False})
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        self.engine.persist_translation(job)
        self.engine.jobs.save(job)
        snapshots, cached = [], []
        engine = self.engine

        class FailedTranslator:
            def __init__(self, *_):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None):
                saved = engine.jobs.load(job['id'])
                snapshots.append((saved, read_json(Path(saved['artifacts']['translation']))))
                cached.append(existing)
                raise RuntimeError('provider stopped at 1177')

        with patch.object(providers, 'OllamaTranslator', FailedTranslator):
            with self.assertRaisesRegex(RuntimeError, 'provider stopped'):
                self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        saved, artifact = snapshots[0]
        for index in (0, 2):
            self.assertTrue(saved['segments'][index].get('translation_error'))
            self.assertTrue(saved['segments'][index]['translation_needs_review'])
            self.assertEqual(artifact['segments'][index]['translation_error'], saved['segments'][index]['translation_error'])
            self.assertTrue(artifact['segments'][index]['translation_needs_review'])
        self.assertEqual(cached, [{'1': 'Bản sửa tay'}])
        self.assertEqual(saved['segments'][1]['translation'], 'Bản sửa tay')
        self.assertTrue(saved['segments'][1]['translation_manual'])
        self.assertTrue(saved['segments'][1]['translation_needs_review'])
        self.assertFalse(saved['segments'][1].get('translation_error'))

    def test_only_content_exhausted_pending_ids_are_marked(self):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'transcribe'})
        before = []

        def fail(_translator, segments, options, emit, *, existing=None, on_batch=None):
            before.extend(self.engine.jobs.load(project['id'])['segments'])
            raise providers.TranslationContentExhausted(['0'], 'bản dịch không hợp lệ')

        with patch.object(providers.OllamaTranslator, 'translate', fail):
            with self.assertRaisesRegex(RuntimeError, 'Dịch đoạn 0'):
                self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'translate'})
        self.assertTrue(all(not item.get('translation_error') for item in before))
        saved = self.engine.jobs.load(project['id'])
        self.assertTrue(saved['segments'][0].get('translation_error'))
        self.assertTrue(saved['segments'][0].get('translation_needs_review'))
        self.assertFalse(saved['segments'][1].get('translation_error'))
        self.assertFalse(saved['segments'][1].get('translation_needs_review'))

    def test_pause_cancel_and_setup_failure_do_not_label_pending_rows_as_translation_errors(self):
        for error_type in (Paused, Cancelled, providers.LanguageValidationUnavailable, providers.OllamaUnavailable,
                           FileNotFoundError, RuntimeError):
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

    def test_qa_translation_repair_preserves_selected_manual_recording(self):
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
        self.assertTrue(providers.valid_translation(item['text'], item['translation']))
        self.engine.jobs.save(job)
        done = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        repaired = done['segments'][0]
        self.assertEqual(repaired['translation'], 'Việt 0')
        self.assertIsNone(repaired.get('translation_error'))
        self.assertTrue(repaired['audio_manual'])
        self.assertEqual(repaired['audio_path'], str(selected))
        self.assertEqual(selected.read_bytes(), original)

    def test_known_semantic_error_is_preserved_and_excluded_even_when_language_passes(self):
        job = self.translated()
        item = job['segments'][0]
        item.update(translation='Màu bao xanh', translation_error='QA: sai ý nguồn', translation_needs_review=True)
        self.assertTrue(providers.valid_translation(item['text'], item['translation']))
        self.engine.jobs.save(job)
        seen = []

        def fail(_translator, segments, options, emit, *, existing=None, on_batch=None):
            seen.append((existing, self.engine.jobs.load(job['id'])['segments'][0]))
            raise RuntimeError('provider stopped')

        with patch.object(providers.OllamaTranslator, 'translate', fail):
            with self.assertRaisesRegex(RuntimeError, 'provider stopped'):
                self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        self.assertNotIn('0', seen[0][0])
        self.assertEqual(seen[0][1]['translation_error'], 'QA: sai ý nguồn')
        self.assertTrue(seen[0][1]['translation_needs_review'])

    def test_accepted_automatic_translation_clears_error_and_review_flag(self):
        job = self.translated()
        job['segments'][0].update(translation='Màu bao xanh', translation_error='QA: sai ý nguồn', translation_needs_review=True)
        self.engine.jobs.save(job)
        changed = self.engine.dispatch({'action': 'run_stage', 'job_id': job['id'], 'stage': 'translate'})
        item = changed['segments'][0]
        self.assertEqual(item['translation'], 'Việt 0')
        self.assertIsNone(item.get('translation_error'))
        self.assertFalse(item['translation_needs_review'])

    def test_unchanged_flagged_text_cannot_clear_error_through_auto_edit_retranslation_or_import(self):
        bad_text = "vêtú d'une simple"
        for action in ('run_stage', 'edit_segment', 'retranslate_segment', 'import_artifact'):
            with self.subTest(action=action):
                job = self.translated()
                item = job['segments'][0]
                item.update(translation=bad_text, translation_error='QA: đã xác nhận sai nghĩa', translation_needs_review=True)
                self.assertTrue(providers.valid_translation(item['text'], bad_text))
                self.engine.jobs.save(job)

                def unchanged(_translator, segments, options, emit, target_id=None, *, existing=None, on_batch=None):
                    if on_batch:
                        on_batch({'0': bad_text})
                    return dict(existing or {}, **{'0': bad_text})

                request = {'action': action, 'job_id': job['id'], 'segment_id': '0', 'text': bad_text}
                if action == 'run_stage':
                    request['stage'] = 'translate'
                if action == 'import_artifact':
                    imported = self.fixture.root / 'unchanged.json'
                    imported.write_text(json.dumps([{'id': '0', 'translation': bad_text}]), encoding='utf-8')
                    request.update(stage='translate', path=str(imported))
                with patch.object(providers.OllamaTranslator, 'translate', unchanged):
                    with self.assertRaisesRegex(ValueError, 'đoạn 0'):
                        self.engine.dispatch(request)
                saved = self.engine.jobs.load(job['id'])['segments'][0]
                self.assertEqual(saved['translation'], bad_text)
                self.assertEqual(saved['translation_error'], 'QA: đã xác nhận sai nghĩa')
                self.assertTrue(saved['translation_needs_review'])

    def test_explicit_error_blocks_stage_receipts_and_export_but_review_flag_alone_does_not(self):
        job = self.translated(complete=True)
        item = job['segments'][0]
        item.update(translation_needs_review=True)
        for stage in ('translate', 'synthesize', 'align', 'mux'):
            self.assertTrue(self.engine.valid_stage(job, stage), stage)
        item['translation_error'] = 'QA: cần kiểm tra nghĩa'
        for stage in ('translate', 'synthesize', 'align', 'mux'):
            self.assertFalse(self.engine.valid_stage(job, stage), stage)
        with self.assertRaisesRegex(ValueError, 'Bản dịch'):
            self.engine.export(job)

    def test_synthesis_and_speech_file_reject_error_before_reusing_selected_audio(self):
        job = self.translated(complete=True)
        item = job['segments'][0]
        item.update(translation_error='QA: cần kiểm tra nghĩa', translation_needs_review=True)
        current = Path(item['audio_path'])
        original = current.read_bytes()
        with patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('must not construct TTS')):
            with self.assertRaisesRegex(ValueError, 'QA: cần kiểm tra nghĩa'):
                self.engine.stage_synthesize(job)
        with self.assertRaisesRegex(ValueError, 'QA: cần kiểm tra nghĩa'):
            self.engine.speech_file(None, item['translation'], job['options'], self.engine.tts_key(), current, segment=item)
        self.assertEqual(current.read_bytes(), original)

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
