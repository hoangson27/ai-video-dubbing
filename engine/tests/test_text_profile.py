import copy
import importlib.util
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers
from test_providers import MODEL


def term(source, translation, *, spoken='', ids=(), status='proposed'):
    return {'source': source, 'translation': translation, 'spoken': spoken,
            'source_ids': list(ids), 'status': status}


class TextProfileTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('dubbing.text_profile'))

    def test_profile_normalization_omits_empty_values_and_applies_confirmed_terms_only(self):
        from dubbing.text_profile import confirmed_terms, normalize_text_profile

        self.assertIsNone(normalize_text_profile(None))
        self.assertIsNone(normalize_text_profile({'version': 1, 'topic': '  ', 'terms': []}))
        options = {'text_profile': {'version': 1, 'topic': '  Hội thoại  ', 'terms': [
            term(' Lina ', ' Linh ', spoken=' Lin ', ids=['1', '1'], status='confirmed'),
            term('Montréal', 'Môn-trê-an'),
        ]}}
        original = copy.deepcopy(options)
        self.assertEqual(normalize_text_profile(options['text_profile'])['topic'], 'Hội thoại')
        self.assertEqual(confirmed_terms(options), [term('Lina', 'Linh', spoken='Lin', ids=['1'], status='confirmed')])
        self.assertEqual(options, original)

    def test_profile_rejects_malformed_or_conflicting_members_and_enforces_limits(self):
        from dubbing.text_profile import confirmed_terms, normalize_text_profile

        cases = [[], {'version': 2}, {'version': True}, {'version': 1, 'topic': 'a' * 1001},
                 {'version': 1, 'terms': [term('x' * 241, 'Huế')]},
                 {'version': 1, 'terms': [term('Lina', 'Linh', ids=map(str, range(13)))]},
                 {'version': 1, 'terms': [term(str(i), 'Huế') for i in range(129)]},
                 {'version': 1, 'terms': [term('Lina', 'Linh', status='automatic')]},
                 {'version': 1, 'terms': [term('Lina', 'Linh'), term('LINA', 'Li Na')]}]
        for profile in cases:
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                normalize_text_profile(profile)
        self.assertEqual(confirmed_terms({'text_profile': cases[-1]}), [])

    def test_profile_windows_cover_beginning_middle_and_end_without_duplicating_cues(self):
        from dubbing.text_profile import profile_windows

        rows = [{'id': str(i), 'text': 'x' * (5000 if i == 0 else 100)} for i in range(240)]
        original = copy.deepcopy(rows)
        windows = profile_windows(rows)
        identities = [[int(row['id']) for row in window] for window in windows]
        self.assertEqual(len(windows), 8)
        self.assertEqual(identities[0][0], 0)
        self.assertEqual(identities[-1][-1], 239)
        self.assertTrue(any(90 <= window[0] <= 150 for window in identities))
        self.assertTrue(all(len(window) <= 12 for window in windows))
        self.assertTrue(all(sum(len(row['text']) for row in window) <= 3000 for window in windows))
        flattened = [i for window in identities for i in window]
        self.assertEqual(flattened, sorted(set(flattened)))
        self.assertEqual(rows, original)

    def test_profile_proposal_requires_a_term_occurrence_in_each_kept_evidence_cue(self):
        from dubbing.text_profile import propose_profile_window

        rows = [{'id': '1', 'text': 'Jean is visiting Que\u0301bec.'},
                {'id': '2', 'text': '今天在東京下雨'}, {'id': '3', 'text': 'They met Joanna.'}]
        model_output = {'topic': 'Du lịch', 'terms': [
            term('Québec', 'Québec', spoken='Kê-béc', ids=['1', '2', 'missing'], status='confirmed'),
            term('東京', 'Tokyo', ids=['2']),
            term('Ann', 'An', ids=['3']),
            term('Paris', 'Pa-ri', ids=['1']),
            term('Jean', 'Giăng', ids=['2']),
        ]}
        response = {'done': True, 'message': {'content': json.dumps(model_output)}}
        with patch.object(providers, 'ollama_models', return_value=[MODEL]), \
             patch.object(providers, 'ollama_request', return_value=response) as request:
            result = propose_profile_window(rows, {'ollama_model': MODEL['name']}, lambda *_: None)
        request.assert_called_once()
        self.assertEqual(request.call_args.args[0], '/api/chat')
        self.assertEqual(result['terms'], [term('Québec', 'Québec', spoken='Kê-béc', ids=['1']),
                                          term('東京', 'Tokyo', ids=['2'])])
        self.assertEqual(result['conflicts'], [])
        self.assertEqual(result['_receipt']['ids'], ['1', '2', '3'])
        self.assertEqual(result['_receipt']['response'], response)

    def test_proposal_checkpoint_receives_completed_result_before_cancellation_sensitive_log(self):
        from dubbing.text_profile import propose_profile_window

        class Cancelled(RuntimeError):
            pass

        rows = [{'id': '1', 'text': 'Lina lives in Paris.'}]
        suggested = term('Lina', 'Linh', ids=['1'])
        response = {'done': True, 'message': {'content': json.dumps({'topic': '', 'terms': [suggested]})}}
        saved = []
        self.assertIn('on_result', inspect.signature(propose_profile_window).parameters)
        with tempfile.TemporaryDirectory() as temporary:
            marker = Path(temporary) / 'cancel'

            def request(*_args, **_kwargs):
                marker.touch()
                return response

            def emit(*_):
                if marker.exists():
                    raise Cancelled('cancel after response')

            with patch.object(providers, 'ollama_models', return_value=[MODEL]), \
                 patch.object(providers, 'ollama_request', side_effect=request) as chat_request:
                with self.assertRaises(Cancelled):
                    propose_profile_window(rows, {'ollama_model': MODEL['name']}, emit, on_result=saved.append)

        chat_request.assert_called_once()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]['terms'], [suggested])
        self.assertEqual(saved[0]['_receipt'], {'ids': ['1'], 'request': chat_request.call_args.args[1], 'response': response})

    def test_profile_merges_repeated_terms_and_surfaces_conflicts(self):
        from dubbing.text_profile import merge_profile_proposals

        results = merge_profile_proposals([
            {'topic': 'Hội thoại', 'terms': [term('Lina', 'Linh', ids=['1']), term('東京', 'Tokyo', ids=['1'])]},
            {'terms': [term('LINA', 'Linh', ids=['2'], status='confirmed'), term('東京', 'Tô-ky-ô', ids=['2'])]},
        ])
        self.assertEqual(results['topic'], 'Hội thoại')
        self.assertEqual(results['terms'], [term('Lina', 'Linh', ids=['1', '2'])])
        self.assertEqual(results['conflicts'], [{'source': '東京', 'alternatives': [
            term('東京', 'Tokyo', ids=['1']), term('東京', 'Tô-ky-ô', ids=['2']),
        ]}])
        self.assertEqual(merge_profile_proposals([results]), results)


if __name__ == '__main__':
    unittest.main()
