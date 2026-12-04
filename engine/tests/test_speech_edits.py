"""Explicit speech edits preserve captions, audio history and approval boundaries."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers, spoken


class SpeechEditTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('dubbing.speech_edits'),
                             'Explicit speech proposal/approval workflow is missing')
        from dubbing.speech_edits import SpeechEdits
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        engine = fixture.engine
        if not isinstance(engine, SpeechEdits):
            engine.__class__ = type('SpeechEditEngine', (SpeechEdits, type(engine)), {})
        self.engine = engine
        created = fixture.create(new_project=True)
        translated = engine.dispatch({'action': 'run', 'job_id': created['id'], 'stop_after': 'translate'})
        self.job = engine.jobs.load(translated['id'])
        self.job['options']['source_language'] = 'vi'
        self.row = self.job['segments'][0]
        self.row.update(text='Chúng ta sẽ bắt đầu vào buổi sáng.', translation='Chúng ta sẽ bắt đầu vào buổi sáng.')
        engine.stage_synthesize(self.job)
        self.engine.job = self.job
        self.requests = []

    def propose(self, text, **reply):
        def local(endpoint, payload=None, **kwargs):
            self.requests.append((endpoint, payload))
            if endpoint == '/api/tags':
                return {'models': [{'model': 'qwen2.5:3b', 'size': 100, 'digest': 'local-test'}]}
            self.assertEqual(endpoint, '/api/chat')
            return {'model': 'qwen2.5:3b', 'done': True, 'done_reason': 'stop',
                    'message': {'role': 'assistant', 'content': json.dumps({'text': text}, ensure_ascii=False)}, **reply}
        with patch.object(providers, 'ollama_request', local):
            return self.engine.propose_spoken_text(self.job, {'segment_id': self.row['id']})

    def apply(self, text, **request):
        return self.engine.apply_spoken_text(self.job, {'segment_id': self.row['id'], 'text': text, **request})

    def test_proposal_preserves_translation_spoken_input_and_existing_audio(self):
        before = copy.deepcopy(self.row)
        self.propose('Ta bắt đầu buổi sáng.')
        self.assertEqual(self.row['speech_proposal']['status'], 'proposed')
        self.assertEqual(self.row['speech_proposal']['text'], 'Ta bắt đầu buổi sáng.')
        self.assertEqual(spoken.spoken_input(self.row, self.job['options']), 'Chúng ta sẽ bắt đầu vào buổi sáng.')
        for field in ('text', 'translation', 'audio_path', 'audio_key'):
            self.assertEqual(self.row[field], before[field])
        self.assertEqual(sum(endpoint == '/api/chat' for endpoint, _ in self.requests), 1)
        self.assertEqual(self.requests[-1][1]['model'], 'qwen2.5:3b')
        self.assertTrue(Path(self.row['speech_proposal']['receipt']).is_file())
        self.assertEqual(self.job['status'], 'edited')

    def test_approval_changes_only_speech_and_clearing_restores_translation(self):
        other = copy.deepcopy(self.job['segments'][1])
        old_audio = Path(self.row['audio_path'])
        old_bytes = old_audio.read_bytes()
        self.propose('Ta bắt đầu buổi sáng.')
        key = self.row['speech_proposal']['base_key']
        self.apply('Ta bắt đầu buổi sáng.', proposal_key=key)
        self.assertEqual(spoken.spoken_input(self.row, self.job['options']), 'Ta bắt đầu buổi sáng.')
        self.assertEqual(self.row['translation'], 'Chúng ta sẽ bắt đầu vào buổi sáng.')
        self.assertIsNone(self.row['audio_path'])
        self.assertEqual(old_audio.read_bytes(), old_bytes)
        self.assertEqual(self.job['segments'][1]['audio_key'], other['audio_key'])
        self.assertEqual(self.job['segments'][1]['audio_path'], other['audio_path'])
        self.assertNotEqual(self.job['stages']['align']['status'], 'ready')
        self.engine.clear_spoken_text(self.job, {'segment_id': self.row['id']})
        self.assertEqual(spoken.spoken_input(self.row, self.job['options']), 'Chúng ta sẽ bắt đầu vào buổi sáng.')

    def test_stale_proposal_cannot_be_approved_but_current_manual_draft_can(self):
        self.propose('Ta bắt đầu buổi sáng.')
        key = self.row['speech_proposal']['base_key']
        self.row['translation'] = 'Chúng ta sẽ bắt đầu vào buổi chiều.'
        with self.assertRaisesRegex(ValueError, 'hết hạn|thay đổi|duyệt lại'):
            self.apply('Ta bắt đầu buổi sáng.', proposal_key=key)
        self.apply('Ta bắt đầu buổi chiều.')
        self.assertEqual(spoken.spoken_input(self.row, self.job['options']), 'Ta bắt đầu buổi chiều.')

    def test_approved_edit_rejects_changed_own_dependencies_without_refresh(self):
        changes = [('text', 'Lời gốc mới.'), ('translation', 'Bản dịch mới.'), ('start', .01), ('end', .39)]
        for field, value in changes:
            with self.subTest(field=field):
                baseline = copy.deepcopy(self.row)
                self.apply('Ta bắt đầu buổi sáng.')
                self.row[field] = value
                with self.assertRaisesRegex(ValueError, 'duyệt lại|hết hạn|thay đổi'):
                    spoken.spoken_input(self.row, self.job['options'])
                self.row.clear()
                self.row.update(baseline)
        for field, value in [('voice', 'other'), ('speed', 1.1), ('pronunciations', 'Ta = Tôi'),
                             ('text_profile', {'version': 1, 'topic': 'new', 'terms': []})]:
            with self.subTest(option=field):
                baseline = copy.deepcopy(self.job['options'])
                self.apply('Ta bắt đầu buổi sáng.')
                self.job['options'][field] = value
                with self.assertRaisesRegex(ValueError, 'duyệt lại|hết hạn|thay đổi'):
                    spoken.spoken_input(self.row, self.job['options'])
                self.job['options'] = baseline
                self.row.pop('speech_override', None)

    def test_neighbor_edit_invalidates_projection_without_file_io(self):
        from dubbing.speech_edits import refresh_speech_edits
        self.apply('Ta bắt đầu buổi sáng.')
        self.job['segments'][1]['start'] += .1
        with patch('builtins.open', side_effect=AssertionError('refresh must not read files')), \
                patch.object(providers, 'ollama_request', side_effect=AssertionError('refresh must not call model')):
            projected = refresh_speech_edits(copy.deepcopy(self.job))
        self.assertEqual(projected['segments'][0]['speech_override']['status'], 'stale')
        self.assertEqual(self.row['speech_override']['status'], 'approved')
        with self.assertRaisesRegex(ValueError, 'duyệt lại|hết hạn|thay đổi'):
            spoken.spoken_input(projected['segments'][0], projected['options'])

    def test_quantity_unit_confirmed_name_and_negation_changes_are_rejected(self):
        self.row.update(text='田中 không dùng １２．５ kg đường.', translation='Ta na ka không dùng １２．５ kg đường.')
        self.job['options']['text_profile'] = {'version': 1, 'terms': [
            {'source': '田中', 'translation': 'Ta na ka', 'spoken': 'Ta na ka', 'status': 'confirmed'}]}
        old_audio = self.row['audio_path']
        for candidate in ('Ta na ka không dùng 15 kg đường.', 'Ta na ka không dùng 12.5 g đường.',
                          'Ta na ka dùng 12.5 kg đường.', 'Không dùng 12.5 kg đường.'):
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                self.apply(candidate)
            self.assertEqual(self.row['audio_path'], old_audio)
            self.assertNotIn('speech_override', self.row)
        self.apply('Ta na ka không dùng 12,5 kg đường.')
        self.assertEqual(spoken.spoken_input(self.row, self.job['options']), 'Ta na ka không dùng 12,5 kg đường.')

    def test_manual_take_is_archived_and_new_confirmation_is_required(self):
        from dubbing.manual_audio import manual_take_status, select_manual_take
        path = self.row['audio_path']
        original = Path(path).read_bytes()
        select_manual_take(self.row, self.job['options'], path, spoken.spoken_input(self.row, self.job['options']))
        self.apply('Ta bắt đầu buổi sáng.')
        self.assertEqual(manual_take_status(self.row, self.job['options']), 'unconfirmed')
        self.assertTrue(self.row['manual_take_pending'])
        self.assertEqual(self.row['manual_takes'][-1]['audio_path'], path)
        self.assertEqual(Path(path).read_bytes(), original)
        self.engine.clear_spoken_text(self.job, {'segment_id': self.row['id']})
        self.assertTrue(self.row['manual_take_pending'])
        self.assertEqual(len(self.row['manual_takes']), 1)

    def test_embedded_numeric_terms_and_small_concentration_units_cannot_disappear(self):
        self.row.update(text='Vitamin B12 có nồng độ 5 ppm.', translation='Vitamin B12 có nồng độ 5 ppm.')
        for text in ('Vitamin B có nồng độ 5 ppm.', 'Vitamin B12 có nồng độ 5 ppb.'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'số|đơn vị'):
                self.apply(text)

    def test_reapplying_current_manual_draft_preserves_audio_and_history(self):
        self.apply('Ta bắt đầu buổi sáng.')
        self.row.update(audio_path='current-approved.wav', audio_key='approved-audio')
        self.apply('Ta bắt đầu buổi sáng.')
        self.assertEqual(self.row['audio_path'], 'current-approved.wav')
        self.assertEqual(self.row['audio_key'], 'approved-audio')
        self.assertFalse(self.row.get('speech_edit_history'))

    def test_foreign_script_or_normalizer_loss_cannot_be_approved(self):
        with self.assertRaises(ValueError):
            self.apply('我们早上开始。')
        before = self.row['audio_path']
        with patch.object(providers, 'vieneu_text_preflight', return_value=('Mất chữ', ['Mất'], [(4, 7)])):
            with self.assertRaisesRegex(ValueError, 'chuẩn hóa|bỏ|mất'):
                self.apply('Ta bắt đầu buổi sáng.')
        self.assertEqual(self.row['audio_path'], before)

    def test_numeric_magnitudes_composite_units_and_currency_symbols_are_preserved(self):
        for original, changed in [('Giá là 5 triệu đồng.', 'Giá là 5 tỷ đồng.'),
                                  ('Giữ ở 5 độ C.', 'Giữ ở 5 độ F.'),
                                  ('Mật độ là 5 kg/m².', 'Mật độ là 5 kg/m³.'),
                                  ('Giá là $5.', 'Giá là €5.')]:
            with self.subTest(original=original):
                self.row.pop('speech_override', None)
                self.row.update(text=original, translation=original)
                with self.assertRaisesRegex(ValueError, 'số|đơn vị'):
                    self.apply(changed)

    def test_unavailable_helper_preserves_audio_and_explains_manual_fallback(self):
        audio = self.row['audio_path']
        with patch.object(providers, 'ollama_request', return_value={'models': []}):
            self.engine.propose_spoken_text(self.job, {'segment_id': self.row['id']})
        proposal = self.row['speech_proposal']
        self.assertEqual(proposal['status'], 'unavailable')
        self.assertIn('thủ công', proposal['reason'])
        self.assertEqual(self.row['audio_path'], audio)

    def test_helper_honors_stage_cpu_and_legacy_hardware_cpu(self):
        for settings in ({'translation_device': 'cpu', 'hardware_mode': 'gpu'}, {'hardware_mode': 'cpu'}):
            with self.subTest(settings=settings):
                self.engine.settings.update(settings)
                self.propose('Ta bắt đầu buổi sáng.')
                self.assertEqual(self.requests[-1][1]['options'].get('num_gpu'), 0)

    def test_helper_context_budget_grows_and_never_truncates_source(self):
        contexts = []
        for source in ('Nguồn ngắn.', 'x' * 3500):
            self.row['text'] = source
            self.propose('Ta bắt đầu buổi sáng.')
            payload = self.requests[-1][1]
            self.assertEqual(json.loads(payload['messages'][-1]['content'])['source'], source)
            context = payload['options'].get('num_ctx', 0)
            self.assertIn(context, (2048, 4096, 8192))
            self.assertGreaterEqual(context, sum(len(item['content'].encode('utf-8')) for item in payload['messages']) + 1152)
            contexts.append(context)
        self.assertGreater(contexts[1], contexts[0])
        self.row['text'] = '長' * 20_000
        self.requests.clear()
        self.propose('Ta bắt đầu buổi sáng.')
        self.assertFalse(any(endpoint == '/api/chat' for endpoint, _ in self.requests))
        self.assertIn(self.row['speech_proposal']['status'], ('rejected', 'unavailable'))
        self.assertIn('thủ công', self.row['speech_proposal']['reason'])

    def test_helper_only_sends_relevant_confirmed_terms_with_count_and_size_bounds(self):
        for width in (1, 100):
            terms = [{'source': f'Term{i}' + 'a' * width, 'translation': f'Tên{i}' + 'b' * width,
                      'spoken': f'Tên{i}' + 'c' * width, 'status': 'confirmed'} for i in range(20)]
            self.job['options']['text_profile'] = {'version': 1, 'terms': terms + [
                {'source': 'Absent', 'translation': 'Không liên quan', 'status': 'confirmed'},
                {'source': 'Proposed', 'translation': 'Chưa duyệt', 'status': 'proposed'}]}
            self.row['text'] = ' '.join(term['source'] for term in terms) + ' Proposed'
            self.propose('Ta bắt đầu buổi sáng.')
            selected = json.loads(self.requests[-1][1]['messages'][-1]['content'])['confirmed_terms']
            self.assertLessEqual(len(selected), 12)
            self.assertLessEqual(sum(len(term.get(field, '')) for term in selected
                                     for field in ('source', 'translation', 'spoken')), 1200)
            self.assertFalse(any(term['source'] in ('Absent', 'Proposed') for term in selected))

    def test_unchanged_longer_incomplete_and_remote_candidates_are_not_useful(self):
        cases = [(self.row['translation'], {}), ('Chúng ta chắc chắn sẽ bắt đầu vào buổi sáng.', {}),
                 ('Ta bắt đầu buổi sáng.', {'done_reason': 'length'}),
                 ('Ta bắt đầu buổi sáng.', {'remote_host': 'cloud.invalid'})]
        for text, reply in cases:
            with self.subTest(text=text, reply=reply):
                audio = self.row['audio_path']
                self.propose(text, **reply)
                self.assertIn(self.row['speech_proposal']['status'], ('rejected', 'unavailable'))
                self.assertEqual(self.row['audio_path'], audio)
                self.assertNotIn('speech_override', self.row)

    def test_response_and_proposal_are_persisted_before_cancellation_sensitive_log(self):
        from dubbing.pipeline import Cancelled
        def cancelled(*_):
            raise Cancelled('after result')
        with patch.object(self.engine, 'log', cancelled), self.assertRaises(Cancelled):
            self.propose('Ta bắt đầu buổi sáng.')
        saved = self.engine.jobs.load(self.job['id'])['segments'][0]['speech_proposal']
        self.assertEqual(saved['text'], 'Ta bắt đầu buổi sáng.')
        self.assertEqual(saved['status'], 'proposed')
        self.assertTrue(Path(saved['receipt']).is_file())
        receipt = json.loads(Path(saved['receipt']).read_text(encoding='utf-8'))
        self.assertIn('response', receipt)
        self.assertIn('prompt_version', receipt['identity'])


if __name__ == '__main__':
    unittest.main()
