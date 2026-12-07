import copy
import inspect
import json
import sys
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from dubbing import providers
from dubbing.pipeline import Cancelled
import test_projects

try:
    from dubbing.source_repair import repair_source_warnings
except ImportError:
    repair_source_warnings = None


def recognized(text, words, *, confidence=-.2):
    return [{'id': '1', 'start': words[0][1], 'end': words[-1][2], 'text': text,
             'asr_metadata': {'avg_logprob': confidence, 'no_speech_prob': .01,
                              'compression_ratio': 1., 'language_probability': .99, 'language': 'en'},
             'words': [{'word': word, 'start': start, 'end': end, 'probability': .97}
                       for word, start, end in words]}]


class SourceRepairTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        created = self.fixture.create(new_project=True)
        self.engine.dispatch({'action': 'run', 'job_id': created['id'], 'stop_after': 'translate'})
        self.job = self.engine.jobs.load(created['id'])
        self.directory = self.engine.jobs.directory(created['id'])

    def repair(self, issues):
        self.assertTrue(callable(repair_source_warnings), 'Source warning repair is not implemented')
        return repair_source_warnings(self.engine, self.job, issues)

    def test_isolated_uncertain_cue_replaces_text_only_with_confident_word_evidence(self):
        row, neighbor = self.job['segments']
        row['asr_warning'] = 'Nhận dạng chưa chắc chắn'
        row['asr_metadata'] = {'avg_logprob': -1.6}
        untouched = copy.deepcopy(neighbor)
        response = recognized('Correct source.', [('Correct', .05, .20), (' source.', .21, .35)])
        def recognize(path, settings, language, data_dir, emit, **kwargs):
            self.assertTrue(kwargs['detailed'])
            self.assertEqual(language, 'auto')
            with wave.open(str(path)) as audio:
                self.assertLessEqual(audio.getnframes() / audio.getframerate(), .5)
            return response
        with patch.object(providers, 'transcribe', side_effect=recognize) as model:
            outcomes = self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
        self.assertEqual(outcomes[0]['status'], 'fixed')
        self.assertEqual((row['id'], row['text'], row['start'], row['end']), ('0', 'Correct source.', .05, .35))
        self.assertFalse(row.get('asr_warning'))
        self.assertEqual(row['asr_metadata']['avg_logprob'], -.2)
        self.assertFalse(row.get('source_manual'))
        self.assertTrue(row.get('translation_stale'))
        self.assertEqual(neighbor['text'], untouched['text'])
        self.assertEqual((neighbor['start'], neighbor['end']), (untouched['start'], untouched['end']))
        self.assertEqual(model.call_count, 1)

    def test_low_confidence_does_not_clear_source_warning_or_change_content(self):
        row = self.job['segments'][0]
        row['asr_warning'] = 'Nhận dạng chưa chắc chắn'
        before = copy.deepcopy(self.job['segments'])
        response = recognized('Maybe changed.', [('Maybe', .05, .20), (' changed.', .21, .35)], confidence=-1.2)
        with patch.object(providers, 'transcribe', return_value=response):
            outcomes = self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
        self.assertEqual(outcomes[0]['status'], 'unresolved')
        self.assertEqual(self.job['segments'], before)
        self.assertIn('chắc chắn', outcomes[0]['reason'])

    def test_recognition_touching_an_interior_crop_edge_cannot_shorten_source_by_truncation(self):
        row = self.job['segments'][0]
        row['asr_warning'] = 'Nhận dạng chưa chắc chắn'
        before = copy.deepcopy(self.job['segments'])
        # The next untouched cue starts at .5, which limits this recognition window.
        response = recognized('Partial source', [('Partial', .05, .2), (' source', .21, .5)])
        with patch.object(providers, 'transcribe', return_value=response):
            outcomes = self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
        self.assertEqual(outcomes[0]['status'], 'unresolved')
        self.assertEqual(self.job['segments'], before)
        self.assertIn('biên', outcomes[0]['reason'])

    def test_overlapping_cues_use_complete_ordered_word_mapping_without_deleting_ids(self):
        first, second = self.job['segments']
        first.update(text='Hello', start=0., end=.7)
        second.update(text='world', start=.4, end=1.)
        response = recognized('Hello world', [('Hello', .1, .35), (' world', .45, .8)])
        with patch.object(providers, 'transcribe', return_value=response):
            outcomes = self.repair([{'segment_id': first['id'], 'code': 'source_overlap'}])
        self.assertEqual(outcomes[0]['status'], 'fixed')
        self.assertEqual([(row['id'], row['text'], row['start'], row['end']) for row in self.job['segments']],
                         [('0', 'Hello', .1, .35), ('1', 'world', .45, .8)])

    def test_ambiguous_duplicate_cues_and_unmapped_words_are_not_silently_removed(self):
        for first_text, second_text, words in (
                ('Yes', 'Yes', [('Yes', .1, .3)]),
                ('Hello', 'world', [('Hello', .1, .3), (' extra', .31, .4), (' world', .5, .8)]),
                ('先', '煎', [('先煎', .1, .8)])):
            with self.subTest(first=first_text, second=second_text):
                first, second = self.job['segments']
                first.update(text=first_text, start=0., end=.7)
                second.update(text=second_text, start=.4, end=1.)
                before = copy.deepcopy(self.job['segments'])
                with patch.object(providers, 'transcribe', return_value=recognized(''.join(w[0] for w in words), words)):
                    outcomes = self.repair([{'segment_id': first['id'], 'code': 'source_overlap'}])
                self.assertEqual(outcomes[0]['status'], 'unresolved')
                self.assertEqual(self.job['segments'], before)

    def test_automatic_overlap_with_manual_middle_keeps_group_and_repairs_independent_cue(self):
        self.job['segments'] = [dict(id=cue_id, text=text, start=start, end=end, asr_warning='Uncertain')
                                for cue_id, text, start, end in [('left', 'Left.', 0., .24),
                                    ('manual', 'Manual.', .2, .4), ('right', 'Right.', .35, .5),
                                    ('separate', 'Separate.', .65, 1.)]]
        self.job['segments'][1].update(source_manual=True, translation_manual=True, translation='Bản đã duyệt.')
        self.job['translation_key'] = self.engine.stage_key(self.job, 'translate')
        before = copy.deepcopy(self.job['segments'][:3])
        response = recognized('Corrected.', [('Corrected.', .17, .42)])
        with patch.object(providers, 'transcribe', return_value=response) as model:
            outcomes = self.repair([dict(segment_id=cue_id, code=code) for cue_id, code in
                                    [('left', 'source_overlap'), ('separate', 'source_asr')]])
        self.assertEqual([item['status'] for item in outcomes], ['unresolved', 'fixed'], outcomes)
        self.assertEqual(self.job['segments'][:3], before)
        self.assertEqual(self.job['segments'][3]['text'], 'Corrected.')
        model.assert_called_once()

    def test_resegment_commits_corroborated_boundary_with_supported_id(self):
        first, second = self.job['segments']
        first.update(text='Add sugar', start=.05, end=.6)
        second.update(text='Add sugar and stir', start=.1, end=.85)
        for row, other in [(first, second), (second, first)]:
            row['asr_metadata'] = {'boundary_alternatives': [
                {field: other[field] for field in ('text', 'start', 'end')},
            ]}
        response = recognized('Add sugar and stir', [('Add sugar and stir', .08, .81)])
        with patch.object(providers, 'transcribe', return_value=response):
            outcomes = self.repair([dict(segment_id=second['id'], code='source_overlap')])
        self.assertEqual(outcomes[0]['status'], 'fixed')
        saved = self.engine.jobs.load(self.job['id'])
        self.assertEqual([(row['id'], row['text']) for row in saved['segments']], [(second['id'], second['text'])])
        self.assertIn('source_repair', saved['segments'][0]['asr_metadata'])

    def test_responses_for_old_source_revision_are_not_applied_or_reused_on_new_input(self):
        row = self.job['segments'][0]
        row['asr_warning'] = 'Uncertain source'
        issue = dict(segment_id=row['id'], code='source_asr')
        response = recognized('First result.', [('First', .05, .2), (' result.', .21, .35)])

        def late(*args, **kwargs):
            row['text'] = 'Updated source.'
            self.job['revision'] += 1
            return response

        with patch.object(providers, 'transcribe', side_effect=late):
            self.assertEqual(self.repair([issue])[0]['status'], 'unresolved')
        self.assertEqual(row['text'], 'Updated source.')
        self.assertTrue(row['asr_warning'])
        with patch.object(providers, 'transcribe', return_value=recognized('New result.', [('New', .05, .2),
                                                                                         (' result.', .21, .35)])) as model:
            self.assertEqual(self.repair([issue])[0]['status'], 'fixed')
        model.assert_called_once()
        self.assertEqual(row['text'], 'New result.')

    def test_confirmed_take_protects_source_even_without_manual_text(self):
        from dubbing.manual_audio import manual_take_status, select_manual_take
        from dubbing.spoken import spoken_input

        row = self.job['segments'][0]
        self.engine.stage_synthesize(self.job)
        select_manual_take(row, self.job['options'], Path(row['audio_path']), spoken_input(row, self.job['options']))
        self.assertEqual(manual_take_status(row, self.job['options']), 'confirmed')
        row['asr_warning'] = 'Uncertain source'
        before = copy.deepcopy(row)
        with patch.object(providers, 'transcribe') as model:
            self.assertEqual(self.repair([dict(segment_id=row['id'], code='source_asr')])[0]['status'], 'unresolved')
        model.assert_not_called()
        self.assertEqual(row, before)

    def test_missing_probability_or_word_coverage_cannot_bless_a_source_repair(self):
        row = self.job['segments'][0]
        row['asr_warning'] = 'Nhận dạng chưa chắc chắn'
        for response in (recognized('Hello extra', [('Hello', .05, .35)]),
                         recognized('Hello', [('Hello', .05, .35)])):
            with self.subTest(response=response):
                if response[0]['text'] == 'Hello':
                    response[0]['asr_metadata'].pop('language_probability')
                before = copy.deepcopy(self.job['segments'])
                # Distinct input prevents this assertion from relying on the prior response receipt.
                row['asr_metadata'] = {'attempt_fixture': response[0]['text']}
                before = copy.deepcopy(self.job['segments'])
                with patch.object(providers, 'transcribe', return_value=response):
                    outcomes = self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
                self.assertEqual(outcomes[0]['status'], 'unresolved')
                self.assertEqual(self.job['segments'], before)

    def test_cancellation_keeps_model_evidence_and_resume_reuses_it_without_another_call(self):
        row = self.job['segments'][0]
        row['asr_warning'] = 'Nhận dạng chưa chắc chắn'
        before = copy.deepcopy(self.job['segments'])
        marker = self.directory / 'test-cancel'
        self.engine.cancel_path = marker
        response = recognized('Correct source.', [('Correct', .05, .2), (' source.', .21, .35)])
        def recognize(*args, **kwargs):
            marker.touch()
            return response
        with patch.object(providers, 'transcribe', side_effect=recognize) as model:
            with self.assertRaises(Cancelled):
                self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
            self.assertEqual(model.call_count, 1)
        self.assertEqual(self.job['segments'], before)
        receipts = list((self.directory / '03-transcript').glob('source-repair-*.json'))
        self.assertEqual(len(receipts), 1)
        receipt = json.loads(receipts[0].read_text(encoding='utf-8'))
        self.assertEqual(receipt['recognized'], response)
        self.assertNotIn('before', receipt)
        self.assertFalse(list((self.directory / '03-transcript').glob('.source-repair-*.part.wav')))
        marker.unlink()
        with patch.object(providers, 'transcribe', side_effect=AssertionError('Response should be reused')):
            outcomes = self.repair([{'segment_id': row['id'], 'code': 'source_asr'}])
        self.assertEqual(outcomes[0]['status'], 'fixed')

    def test_source_audio_outside_owned_project_is_not_read_or_recognized(self):
        self.job['artifacts']['source_audio'] = str(self.fixture.source)
        with patch.object(providers, 'transcribe', side_effect=AssertionError('Unowned file read')):
            result = self.repair([{'segment_id': '0', 'code': 'source_asr'}])
        self.assertEqual(result[0]['status'], 'unresolved')


class DetailedASRTests(unittest.TestCase):
    def test_boundary_resegmentation_requires_corroboration_and_preserves_manual_cues(self):
        from dubbing.source_repair import _resegment_boundary
        members = [
            {'id': '1', 'start': 1., 'end': 1.8, 'text': 'Add the sugar'},
            {'id': '2', 'start': 1.1, 'end': 2.4, 'text': 'Add the sugar then stir it'},
            {'id': '3', 'start': 1.8, 'end': 2.4, 'text': 'then stir it'},
        ]
        for row, alternate in zip(members, (members[1], members[0], members[1])):
            row['asr_metadata'] = {'boundary_alternatives': [
                {key: alternate[key] for key in ('start', 'end', 'text')},
            ]}
        result = recognized('Add the sugar then stir it', [('Add the sugar then stir it', .1, 1.4)])
        self.assertEqual(_resegment_boundary(members, result, 1., 0., 3.)[0]['id'], '2')
        unrelated = recognized('Pour water into the pot', [('Pour water into the pot', .1, 1.4)])
        self.assertFalse(_resegment_boundary(members, unrelated, 1., 0., 3.))
        members[0]['translation_manual'] = True
        self.assertFalse(_resegment_boundary(members, result, 1., 0., 3.))

    def test_detailed_recognition_uses_installed_model_and_exposes_confidence_and_word_timing(self):
        self.assertIn('detailed', inspect.signature(providers.transcribe).parameters)
        captured = {'recognize': []}
        class Model:
            supported_languages = ['ja', 'vi', 'en']
            def __init__(self, *args, **kwargs):
                captured['model'] = kwargs
            def transcribe(self, source, **kwargs):
                captured['recognize'].append(kwargs)
                return iter([SimpleNamespace(start=.1, end=.4, text='  こんにちは。 ', avg_logprob=-.2,
                    no_speech_prob=.01, compression_ratio=1., words=[SimpleNamespace(
                        word='こんにちは。', start=np.float64(.1), end=np.float64(.4),
                        probability=np.float32(.96875))])]), SimpleNamespace(
                            language='ja', language_probability=.99)
        with patch.dict(sys.modules, {'faster_whisper': SimpleNamespace(WhisperModel=Model)}), \
             patch.object(providers, 'whisper_weights', return_value=Path('installed-small')), \
             patch.object(providers, 'configure_offline'):
            result = providers.transcribe(Path('owned.wav'), {'asr_device': 'cpu'}, 'ja', Path('.'), lambda *_: None, detailed=True)
            plain = providers.transcribe(Path('owned.wav'), {'asr_device': 'cpu'}, 'ja', Path('.'), lambda *_: None)
        self.assertTrue(captured['model']['local_files_only'])
        self.assertTrue(captured['recognize'][0]['word_timestamps'])
        self.assertNotIn('word_timestamps', captured['recognize'][1])
        word = result[0]['words'][0]
        self.assertEqual(word, {'word': 'こんにちは。', 'start': .1, 'end': .4, 'probability': .96875})
        self.assertTrue(all(type(word[key]) is float for key in ('start', 'end', 'probability')))
        self.assertEqual(result[0]['asr_metadata']['language_probability'], .99)
        self.assertEqual(plain, [{'id': '1', 'start': .1, 'end': .4, 'text': 'こんにちは。'}])


if __name__ == '__main__':
    unittest.main()
