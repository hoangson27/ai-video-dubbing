import unittest

from dubbing.pipeline import job_options


class PipelinePreferencesTests(unittest.TestCase):
    def test_optional_preferences_are_trimmed_and_persisted_without_changing_defaults(self):
        legacy = job_options({})
        self.assertEqual(job_options({'character_names': '', 'addressing': '  ', 'pronunciations': ''}), legacy)
        result = job_options({'character_names': '  Alice = An  ', 'addressing': ' Ngôi kể: anh/cô ',
                              'pronunciations': ' Alice = A lít '})
        self.assertEqual(result['character_names'], 'Alice = An')
        self.assertEqual(result['addressing'], 'Ngôi kể: anh/cô')
        self.assertEqual(result['pronunciations'], 'Alice = A lít')
        self.assertEqual(result['target_language'], 'vi')

    def test_preferences_reject_invalid_types_oversized_values_and_invalid_rules(self):
        for field, limit in [('character_names', 4000), ('addressing', 1000), ('pronunciations', 4000)]:
            for value in [[], {'name': 'bad'}, 'a' * (limit + 1)]:
                with self.subTest(field=field, value_type=type(value).__name__), self.assertRaises(ValueError):
                    job_options({field: value})
        with self.assertRaises(ValueError):
            job_options({'pronunciations': 'missing replacement separator'})


if __name__ == '__main__':
    unittest.main()
