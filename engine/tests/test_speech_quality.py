import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing import providers


def assess(source, translation, options=None, *, sdk=False, **fields):
    from dubbing.speech_quality import assess_text
    segment = {'text': source, 'translation': translation, **fields}
    return assess_text(segment, options or {}, check_normalizer=sdk)


def codes(receipt, severity='blockers'):
    return {issue['code'] for issue in receipt[severity]}


class SpeechQualityTests(unittest.TestCase):
    def test_waiting_translation_and_blank_bom_advisories_are_not_review_warnings(self):
        waiting = assess('Source', None, translation_stale=True, translation_needs_review=True)
        self.assertEqual(waiting['status'], 'pending')
        self.assertFalse(waiting['warnings'])
        ready = assess('Source', 'Bản dịch', asr_warning='\ufeff', translation_error=' \n')
        self.assertFalse(ready['warnings'])

    def test_foreign_script_is_blocked_even_when_it_did_not_appear_in_source(self):
        for remainder in ('煎个十秒钟', '焼いてください', '볶아 주세요', 'пожарьте', 'اقليه', 'ผัดให้สุก'):
            with self.subTest(remainder=remainder):
                row = assess('Cook for ten seconds.', f'Chúng ta sẽ {remainder}.')
                self.assertEqual(row['status'], 'blocked')
                self.assertIn('foreign_script', codes(row))

    def test_english_french_echoes_are_blocked_but_vietnamese_names_and_numbers_are_usable(self):
        for language, text in [('en', 'Where are you going?'), ('en', 'Where Are You Going?'),
                               ('fr', 'Un paysage où les oiseaux chantent.'),
                               ('en', 'SHUT DOWN THE REACTOR NOW')]:
            with self.subTest(language=language):
                row = assess(text, text, {'source_language': language})
                self.assertEqual(row['status'], 'blocked')
        for language, text in [('vi', 'Tôi sẽ đến vào buổi sáng.'), ('vi', 'Toi se den vao buoi sang.'),
                               ('fr', 'Jean de La Fontaine'), ('en', 'NASA'), ('ar', '١٢٣')]:
            with self.subTest(text=text):
                row = assess(text, text, {'source_language': language}, sdk=True)
                self.assertIn(row['status'], ('ready', 'review'))

    def test_supported_latin_echo_is_checked_beyond_english_and_french(self):
        for language, text in [('de', 'Und jetzt gehen wir einkaufen.'), ('auto', 'Essen Sie den Reis mit Gemüse.'),
                               ('auto', 'Esto es una frase española sin traducir.')]:
            with self.subTest(language=language, text=text):
                row = assess(text, text, {'source_language': language})
                self.assertEqual(row['status'], 'blocked')
                self.assertIn('source_echo', codes(row))

    def test_short_unknown_language_remains_explicitly_uncertain(self):
        row = assess('Qzxv qzxv', 'Qzxv qzxv', {'source_language': 'xx'})
        self.assertEqual(row['status'], 'review')
        self.assertIn('language_uncertain', codes(row, 'warnings'))

    def test_profile_pronunciation_preserves_display_and_allows_foreign_names(self):
        profile = {'version': 1, 'topic': '', 'terms': [
            {'source': '田中', 'translation': '田中', 'spoken': 'Ta na ka',
             'status': 'confirmed', 'source_ids': []},
        ]}
        row = assess('田中さんが来ます。', 'Tôi gặp 田中.', {'text_profile': profile}, sdk=True)
        self.assertIn(row['status'], ('ready', 'review'))
        self.assertEqual(row['source'], '田中さんが来ます。')
        self.assertEqual(row['translation'], 'Tôi gặp 田中.')
        self.assertEqual(row['spoken_text'], 'Tôi gặp Ta na ka.')
        self.assertIn('confirmed_term', codes(assess('田中さんが来ます。', 'Tôi gặp một người.', {'text_profile': profile})))

    def test_short_name_requires_at_most_review_and_missing_dialogue_blocks_old_wav(self):
        self.assertIn(assess('Mary', 'Mary')['status'], ('ready', 'review'))
        row = assess('Speak now.', '…', audio_path='old.wav', audio_key='old')
        self.assertEqual(row['status'], 'blocked')
        self.assertIn('missing_spoken_text', codes(row))

    def test_confirmed_terms_use_the_same_source_matching_as_profile_evidence(self):
        for term, source in [('Lina', '我们今天去见Lina吧'), ('Straße', 'STRASSE ist geschlossen.')]:
            with self.subTest(term=term):
                options = {'text_profile': {'version': 1, 'terms': [{'source': term, 'translation': 'Linh',
                           'status': 'confirmed'}]}}
                self.assertIn('confirmed_term', codes(assess(source, 'Tôi chưa gặp ai.', options)))

    def test_conflicting_confirmed_readings_require_an_explicit_pronunciation(self):
        terms = [{'source': 'ジーン', 'translation': 'Jean', 'spoken': 'Gin', 'status': 'confirmed'},
                 {'source': 'Жан', 'translation': 'Jean', 'spoken': 'Giăng', 'status': 'confirmed'}]
        for ordered in (terms, terms[::-1]):
            options = {'text_profile': {'version': 1, 'terms': ordered}}
            row = assess('Жан', 'Jean', options)
            self.assertIn('pronunciation_rules', codes(row))
            resolved = assess('Жан', 'Jean', dict(options, pronunciations='Jean = Giăng'), sdk=True)
            self.assertFalse(codes(resolved))
            self.assertEqual(resolved['spoken_text'], 'Giăng')

    def test_punctuation_only_cue_remains_silent_and_pending_translation_has_no_spoken_input(self):
        with patch.object(providers, 'vieneu_text_preflight', create=True, side_effect=AssertionError('silent cue has no SDK call')):
            self.assertEqual(assess('…', '...', sdk=True)['status'], 'ready')
        row = assess('Hello!', None)
        self.assertEqual((row['status'], row['translation'], row['spoken_text']), ('pending', None, ''))

    def test_preflight_runs_the_installed_sdk_and_reports_partial_foreign_script_loss(self):
        row = assess('Fry it for ten seconds.', 'Chúng ta sẽ煎个十秒钟.', sdk=True)
        self.assertIn('tts_dropped_text', codes(row))
        self.assertEqual(row['dropped_spans'], [{'start': 11, 'end': 16, 'text': '煎个十秒钟'}])
        self.assertTrue(row['normalizer_checked'])
        safe = assess('10.5 kg, 100$', 'Giá 10,5 kg, 100$.', sdk=True)
        self.assertFalse(codes(safe))
        formula = 'Công thức: α = 10⁻³.'
        self.assertFalse(codes(assess(formula, formula, {'source_language': 'vi'}, sdk=True)))

    def test_actual_normalizer_receipts_follow_changed_input_and_options(self):
        profile = {'version': 1, 'topic': 'Chương trình', 'terms': []}
        row = assess('Good morning.', 'Chào buổi sáng.', sdk=True)
        self.assertTrue(row['normalizer_checked'])
        unchanged = assess('Good morning.', 'Chào buổi sáng.', speech_quality=row)
        self.assertEqual(unchanged['key'], row['key'])
        self.assertTrue(unchanged['normalizer_checked'])
        for source, translation, options in (
            ('Good afternoon.', 'Chào buổi sáng.', {}),
            ('Good morning.', 'Chào bạn.', {}),
            ('Good morning.', 'Chào buổi sáng.', {'pronunciations': 'Chào = Xin chào'}),
            ('Good morning.', 'Chào buổi sáng.', {'text_profile': profile}),
        ):
            with self.subTest(source=source, translation=translation, options=options):
                changed = assess(source, translation, options, speech_quality=row)
                self.assertNotEqual(changed['key'], row['key'])
                self.assertEqual(changed['normalizer_checked'], changed['spoken_text'] == row['spoken_text'])

    def test_existing_sdk_loss_persists_when_only_nontechnical_inputs_change(self):
        original = assess('10 rupees', 'Giá 10₹.', sdk=True)
        self.assertIn('tts_dropped_text', codes(original))
        updated = assess('10 rupees', 'Giá 10₹.', speech_quality=original, asr_warning='Kiểm tra lời gốc.')
        self.assertNotEqual(updated['key'], original['key'])
        self.assertIn('source_asr', codes(updated, 'warnings'))
        self.assertIn('tts_dropped_text', codes(updated))
        self.assertEqual(updated['dropped_spans'], original['dropped_spans'])

    def test_sdk_preflight_treats_unsupported_numerals_and_punctuation_as_loss(self):
        for expression, lost in [('Số Ⅳ', 'Ⅳ'), ('Số ①', '①'), ('Giá giảm 5‰.', '‰'),
                                 ('Nặng 1．234 kg.', '．'), ('Nặng 1٬234 kg.', '٬')]:
            with self.subTest(expression=expression):
                row = assess(expression, expression, {'source_language': 'vi'}, sdk=True)
                self.assertIn('tts_dropped_text', codes(row))
                self.assertIn(lost, [span['text'] for span in row['dropped_spans']])
        self.assertFalse(codes(assess('½', 'Nửa, viết là ½. Dùng 10⁻³.', sdk=True)))
        self.assertFalse(codes(assess('Chapter IV', 'Chương Ⅳ.', {'pronunciations': 'Ⅳ = bốn'}, sdk=True)))

    def test_numbers_timing_and_source_confidence_are_advisories(self):
        row = assess('12 cans', 'Hai mươi lon nước để cạnh bồn rửa.', start=1, end=1.3,
                     asr_warning='Kiểm tra lời gốc.')
        self.assertEqual(row['status'], 'review')
        self.assertTrue({'numbers', 'source_asr'} <= codes(row, 'warnings'))
        self.assertNotIn('timing', codes(row, 'warnings'))
        self.assertEqual(row['spoken_text'], 'Hai mươi lon nước để cạnh bồn rửa.')


class VieNeuSpeechPreflightTests(unittest.TestCase):
    def test_direct_preflight_preserves_numeric_value_in_real_sdk_chunks(self):
        for text, prepared, spoken in [
            ('Giữ ở −5 °C.', 'Giữ ở âm 5 °C.', 'âm năm độ xê'),
            ('Giữ ở −١٢٫٥ °C.', 'Giữ ở âm 12,5 °C.', 'âm mười hai phẩy năm độ xê'),
            ('Giữ ở -12,5 °C.', 'Giữ ở âm 12,5 °C.', 'âm mười hai phẩy năm độ xê'),
            ('Nhiệt độ là - 10,5 °C.', 'Nhiệt độ là âm 10,5 °C.', 'âm mười phẩy năm độ xê'),
            ('Cân nặng: - 10,5 kg.', 'Cân nặng: âm 10,5 kg.', 'âm mười phẩy năm ki lô gam'),
            ('Từ 5 - 10,5 kg.', 'Từ 5 - 10,5 kg.', 'năm đến mười phẩy năm ki lô gam'),
            ('Tính 5 - 10,5.', 'Tính 5 - 10,5.', 'năm trừ mười phẩy năm'),
            ('Nặng １２．５ kg.', 'Nặng 12.5 kg.', 'mười hai chấm năm ki lô gam'),
            ('Giá ١٢٫٣٤٥ kg.', 'Giá 12 phẩy ba bốn năm kg.', 'mười hai phẩy ba bốn năm ki lô gam'),
            ('Giảm ５０％.', 'Giảm 50%.', 'năm mươi phần trăm'),
            ('Giảm 50﹪.', 'Giảm 50%.', 'năm mươi phần trăm'),
        ]:
            with self.subTest(text=text):
                effective, chunks, dropped = providers.vieneu_text_preflight(text)
                self.assertEqual(effective, prepared)
                self.assertIn(spoken, ' '.join(chunks))
                self.assertEqual(dropped, ())

    def test_spaced_minus_loss_without_clear_unary_context_is_reported(self):
        row = assess('A - 5.', 'A - 5.', sdk=True)
        self.assertIn('tts_dropped_text', codes(row))
        self.assertEqual(row['dropped_spans'], [{'start': 2, 'end': 3, 'text': '-'}])

    def test_direct_synthesis_rejects_partial_loss_before_allocating_voice_model(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            destination = Path(temp) / 'voice.wav'
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            with patch.object(speech, '_load', side_effect=AssertionError('rejected text reached model allocation')):
                with self.assertRaisesRegex(ValueError, 'chuẩn hóa.*mất'):
                    speech.synthesize('Chúng ta sẽ煎个十秒钟.', '', destination)
                with self.assertRaisesRegex(ValueError, 'chuẩn hóa.*mất'):
                    speech.synthesize('Số Ⅳ', '', destination)
            self.assertFalse(destination.exists())
