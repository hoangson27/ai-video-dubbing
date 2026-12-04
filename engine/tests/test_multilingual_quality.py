import unittest

from dubbing import providers
from dubbing.speech_quality import assess_text


class MultilingualQualityTests(unittest.TestCase):
    def assess(self, source, translation, language='auto'):
        return assess_text({'id': 'sample', 'text': source, 'translation': translation,
                            'asr_metadata': {'language': language}}, {})

    def test_untranslated_sentences_follow_source_language_beyond_english_and_french(self):
        samples = {
            'de': 'Das ist eine sehr schöne blaue Jacke.',
            'es': 'Esta es una camisa de color azul.',
            'it': 'Questo è un vestito molto bello.',
            'pt': 'Esta é uma camisa muito bonita e azul.',
            'tr': 'Bana biraz daha su verir misiniz?',
            'pl': 'To jest bardzo piękna niebieska kurtka.',
            'nl': 'Dit is een heel mooie blauwe jas.',
        }
        for language, source in samples.items():
            with self.subTest(language=language):
                result = self.assess(source, source, language)
                self.assertEqual(result['status'], 'blocked')
                self.assertIn('source_echo', [issue['code'] for issue in result['blockers']])

    def test_foreign_latin_sentence_is_detected_without_a_source_language_hint(self):
        for text in ('Das ist eine sehr schöne blaue Jacke.', 'Questo è un vestito molto bello.'):
            with self.subTest(text=text):
                self.assertTrue(self.assess(text, text)['blockers'])

    def test_vietnamese_output_is_accepted_for_each_source_script(self):
        for language, source in [('es', 'Añade un poco de agua.'), ('ru', 'Добавьте немного воды.'),
                                 ('ar', 'أضف القليل من الماء.'), ('ja', '少し水を加えてください。'),
                                 ('ko', '물을 조금 넣어 주세요.'), ('hi', 'थोड़ा पानी डालें।')]:
            with self.subTest(language=language):
                self.assertFalse(self.assess(source, 'Thêm một ít nước.', language)['blockers'])

    def test_existing_advisory_checker_reports_other_latin_languages(self):
        for text in ('Das ist eine sehr schöne blaue Jacke.', 'Questo è un vestito molto bello.'):
            with self.subTest(text=text):
                self.assertIsNotNone(providers.translation_issue('', text))

    def test_names_and_vietnamese_echo_are_not_foreign_sentence_blocks(self):
        for text in ('Jean de La Fontaine', 'Will Smith and Tom Cruise', 'HʼHen Niê', 'Toi dang mac ao xanh.'):
            with self.subTest(text=text):
                self.assertFalse(self.assess(text, text, 'vi')['blockers'])


if __name__ == '__main__':
    unittest.main()
