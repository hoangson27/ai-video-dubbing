import tempfile
import unittest
import wave
from pathlib import Path

from dubbing.asr_chunks import ASRChunks


class ASRBoundaryTests(unittest.TestCase):
    def result(self, left, right):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.wav'
            with wave.open(str(source), 'wb') as audio:
                audio.setparams((1, 1, 10, 0, 'NONE', 'not compressed'))
                audio.writeframes(bytes(1300))
            chunks = ASRChunks(source, root, (), [], root / 'asr.json')
            chunks.chunks = [[{'start': start, 'end': end, 'text': text} for start, end, text in window]
                             for window in (left, right)]
            return chunks.result()

    def test_aligned_punctuation_spacing_and_canonical_unicode_variants_deduplicate(self):
        rows = self.result([(118.8, 120, '  déjà,  l’été !')], [(118.9, 120, 'DE\u0301JA\u0300 L\'ÉTÉ.')])
        self.assertEqual([(row['id'], row['start'], row['end'], row['text']) for row in rows],
                         [('1', 118.8, 120, '  déjà,  l’été !')])
        self.assertFalse(rows[0].get('asr_warning'))

    def test_exact_split_and_merged_hypotheses_keep_the_split_timestamps(self):
        for first, second, combined in [('Bonjour,', 'mon ami.', 'Bonjour mon ami'),
                                        ('先煎', '十秒。', '先 煎 十秒！')]:
            split = [(118.9, 119.8, first), (119.8, 120.8, second)]
            merged = [(119, 120.9, combined)]
            for left, right in ((split, merged), (merged, split)):
                with self.subTest(combined=combined, split_first=left is split):
                    rows = self.result(left, right)
                    self.assertEqual([(row['start'], row['end'], row['text']) for row in rows], split)
                    self.assertTrue(all(not row.get('asr_warning') for row in rows))

    def test_small_timing_overlap_keeps_both_equal_utterances(self):
        rows = self.result([(118.7, 120.2, 'Yes')], [(120, 120.5, 'Yes')])
        self.assertEqual([(row['start'], row['end'], row['text']) for row in rows],
                         [(118.7, 120.2, 'Yes'), (120, 120.5, 'Yes')])

    def test_timing_cannot_collapse_multiple_possible_repetitions(self):
        rows = self.result([(119, 120, 'Yes'), (119.2, 120.2, 'Yes')], [(119.1, 120.1, 'Yes')])
        self.assertEqual([row['start'] for row in rows], [119, 119.1, 119.2])
        self.assertTrue(all(row.get('asr_warning') for row in rows))

    def test_different_hypotheses_keep_inspectable_boundary_evidence(self):
        for left_text, right_text in [('先煎十秒', '先煎四秒'), ('Now here.', 'Nowhere.'),
                                      ('Set to -3.', 'Set to 3.'), ('Use C#.', 'Use C.'),
                                      ('10-20.', '10, 20.')]:
            with self.subTest(left_text=left_text):
                rows = self.result([(119, 121, left_text)], [(119.1, 121, right_text)])
                self.assertEqual([row['text'] for row in rows], [left_text, right_text])
                self.assertTrue(all(row.get('asr_warning') for row in rows))
                self.assertEqual(rows[0].get('asr_metadata', {}).get('boundary_alternatives'),
                                 [{'chunk': 2, 'start': 119.1, 'end': 121, 'text': right_text}])
                self.assertEqual(rows[1].get('asr_metadata', {}).get('boundary_alternatives'),
                                 [{'chunk': 1, 'start': 119, 'end': 121, 'text': left_text}])
