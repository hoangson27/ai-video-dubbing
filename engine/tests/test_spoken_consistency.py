import importlib.util
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.jobs import digest
from test_workflow import tone


class SpokenTextTests(unittest.TestCase):
    def spoken(self):
        self.assertIsNotNone(importlib.util.find_spec('dubbing.spoken'), 'Spoken form module is missing')
        from dubbing import spoken
        return spoken

    def test_literal_longest_first_case_insensitive_boundary_rules_do_not_cascade(self):
        spoken = self.spoken()
        options = {'pronunciations': 'John = Giôn\nJohn Smith = Giôn X mít\nC++ = Xi cộng cộng\nGiôn = changed'}
        self.assertEqual(spoken.prepare_spoken_text('JOHN SMITH, john; Johnson C++ C+++ abcC++.', options),
                         'Giôn X mít, Giôn; Johnson Xi cộng cộng Xi cộng cộng+ abcC++.')

    def test_unicode_decimal_digits_match_provider_input_and_keep_raw_text(self):
        spoken = self.spoken()
        text = 'Xin chào ٠١٢ १२३ ４５６.'
        self.assertEqual(spoken.prepare_spoken_text(text, {}), 'Xin chào 012 123 456.')
        self.assertEqual(text, 'Xin chào ٠١٢ १२३ ４５６.')
        self.assertEqual(spoken.prepare_spoken_text('Giá 10,5%.', {'pronunciations': '  \n'}), 'Giá 10,5%.')

    def test_normalizes_composition_whitespace_and_wide_punctuation_for_speech_only(self):
        raw = '  Ha\u0300o\u00a0  ơi！\r\n\r\n  Giá ３,５ kg。 '
        self.assertEqual(self.spoken().prepare_spoken_text(raw, {}), 'Hào ơi!\nGiá 3,5 kg.')

    def test_preserves_unambiguous_signed_decimals_and_does_not_flatten_powers(self):
        self.assertEqual(self.spoken().prepare_spoken_text('Giữ ở −١٢٫٥ °C, nặng １２．５ kg. Dùng 10⁻³ và ½.', {}),
                         'Giữ ở âm 12,5 °C, nặng 12.5 kg. Dùng 10⁻³ và ½.')

    def test_percent_and_spaced_sign_preparation_preserves_ranges(self):
        text = 'Nhiệt độ là - 10,5 °C. Giảm ５０％ rồi thêm 25﹪. Từ 5 - 10,5 kg.'
        self.assertEqual(self.spoken().prepare_spoken_text(text, {}),
                         'Nhiệt độ là âm 10,5 °C. Giảm 50% rồi thêm 25%. Từ 5 - 10,5 kg.')

    def test_confirmed_pronunciation_folds_and_matches_mixed_script_boundaries(self):
        profile = {'version': 1, 'terms': [
            {'source': 'Straße', 'translation': 'Lina', 'spoken': 'Li na', 'status': 'confirmed'},
        ]}
        options = {'text_profile': profile}
        self.assertEqual(self.spoken().prepare_spoken_text('Đi STRASSE hoặc gặp Lina吧.', options),
                         'Đi Li na hoặc gặp Li na吧.')
        options['pronunciations'] = 'Straße = Sơ tra xê\nLina = Linh'
        self.assertEqual(self.spoken().prepare_spoken_text('Đi STRASSE hoặc gặp Lina吧.', options),
                         'Đi Sơ tra xê hoặc gặp Linh吧.')

    def test_user_pronunciation_wins_over_overlapping_confirmed_profile_term(self):
        profile = {'version': 1, 'topic': '', 'terms': [
            {'source': 'Acme Company', 'translation': 'Acme Company', 'spoken': 'Công ty Ác mi',
             'status': 'confirmed', 'source_ids': []},
            {'source': 'Linux', 'translation': 'Linux', 'spoken': 'Li núc', 'status': 'proposed', 'source_ids': []},
        ]}
        options = {'text_profile': profile, 'pronunciations': 'Company = Côm pa ni'}
        self.assertEqual(self.spoken().prepare_spoken_text('Acme Company dùng Linux.', {'text_profile': profile}),
                         'Công ty Ác mi dùng Linux.')
        self.assertEqual(self.spoken().prepare_spoken_text('Acme Company dùng Linux.', options),
                         'Acme Côm pa ni dùng Linux.')

    def test_validation_rejects_malformed_duplicate_and_oversized_rules(self):
        spoken = self.spoken()
        for raw in (None, {}, 'missing separator', '= spoken', 'John = ', 'John = A\njOHN = B', 'a' * 4001):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                spoken.validate_pronunciations(raw)
        self.assertEqual(spoken.validate_pronunciations(' \n'), [])
        self.assertEqual(spoken.prepare_spoken_text('a.b axb [x]', {'pronunciations': 'a.b = A\n[x] = B'}), 'A axb B')


class SpeechConsistencyTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.engine = fixture, fixture.engine

    def translated(self):
        project = self.fixture.create(new_project=True)
        result = self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'translate'})
        return self.engine.jobs.load(result['id'])

    def test_batch_and_regeneration_use_same_spoken_input_metadata_and_cache_key(self):
        job = self.translated()
        job['options']['pronunciations'] = 'Việt = Việt Nam'
        job['segments'][0]['translation'] = 'Việt ٠١٢'
        inputs = []

        class Speech:
            def __init__(self, *_):
                pass

            def synthesize(self, text, voice, destination):
                inputs.append(text)
                tone(destination, .1)

        with patch.object(providers, 'VieNeuSpeech', Speech):
            self.engine.stage_synthesize(job)
            saved = self.engine.jobs.load(job['id'])
            item = job['segments'][0]
            key = self.engine.segment_audio_key(item, job['options'], self.engine.tts_key())
            self.assertTrue((self.engine.speech_cache / f'tts-{key}.wav').is_file())
            self.assertEqual(saved['segments'][0].get('spoken_text'), 'Việt Nam 012')
            self.assertEqual(saved['segments'][0].get('spoken_text_version'), 'spoken-v1')
            self.assertEqual(item['translation'], 'Việt ٠١٢')
            output = self.engine.jobs.directory(job['id']) / '05-voice' / 'regenerated.wav'
            self.engine.speech_file(Speech(), item['translation'], job['options'], self.engine.tts_key(), output, segment=item)
        self.assertEqual(inputs, ['Việt Nam 012', 'Việt Nam 1', 'Việt Nam 012'])
        self.assertEqual(item['audio_key'], key)

    def test_empty_rules_keep_legacy_keys_and_pronunciation_changes_only_affected_audio(self):
        job = self.translated()
        self.engine.stage_synthesize(job)
        signature = self.engine.tts_key()
        for item in job['segments']:
            expected = digest(signature, item['translation'], job['options']['voice'], job['options']['speed'])
            self.assertEqual(self.engine.segment_audio_key(item, dict(job['options'], pronunciations=' \n'), signature), expected)
        old = [item['audio_path'] for item in job['segments']]
        count = self.fixture.calls['tts']
        job['options']['pronunciations'] = 'Việt 0 = Một'
        self.engine.stage_synthesize(job)
        self.assertEqual(self.fixture.calls['tts'], count + 1)
        self.assertNotEqual(job['segments'][0]['audio_path'], old[0])
        self.assertEqual(job['segments'][1]['audio_path'], old[1])
        self.assertEqual(job['segments'][0].get('spoken_text'), 'Một')

    def test_pronunciation_change_preserves_manual_waveform_and_its_prior_metadata(self):
        job = self.translated()
        self.engine.stage_synthesize(job)
        item = job['segments'][0]
        manual = Path(item['audio_path'])
        original = manual.read_bytes()
        item.update(audio_manual=True, spoken_text='Prior recording', spoken_text_version='prior')
        job['options']['pronunciations'] = 'Việt = Việt Nam'
        with self.assertRaisesRegex(ValueError, 'xác nhận'):
            self.engine.stage_synthesize(job)
        self.assertTrue(item['audio_manual'])
        self.assertEqual(item['audio_path'], str(manual))
        self.assertEqual(manual.read_bytes(), original)
        self.assertEqual(item['spoken_text'], 'Prior recording')
        self.assertEqual(item['spoken_text_version'], 'prior')

    def test_spoken_rules_cannot_turn_original_speech_into_silent_success(self):
        job = self.translated()
        job['options']['pronunciations'] = 'Việt = !!!'
        job['segments'] = [job['segments'][0]]
        job['segments'][0]['translation'] = 'Việt'
        received = []

        class Speech:
            def __init__(self, *_):
                pass

            def synthesize(self, text, voice, destination):
                received.append(text)
                if not providers.contains_speech(text):
                    raise ValueError('Nội dung tạo giọng cần có chữ hoặc số')
                tone(destination, .1)

        with patch.object(providers, 'VieNeuSpeech', Speech), self.assertRaisesRegex(ValueError, 'chữ hoặc số'):
            self.engine.stage_synthesize(job)
        self.assertEqual(received, [])
        self.assertFalse(job['segments'][0].get('audio_path'))


if __name__ == '__main__':
    unittest.main()
