import json
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf

from dubbing import providers


MODEL = {"model": "qwen2.5:3b", "name": "qwen2.5:3b", "size": 1900000000,
         "digest": "local", "details": {"format": "gguf", "family": "qwen2"}}
SEGMENTS = [
    {"id": "2269", "start": 0.0, "end": 1.0, "text": "穿著一件"},
    {"id": "2270", "start": 1.0, "end": 2.0, "text": "藍色的"},
    {"id": "2271", "start": 2.0, "end": 3.0, "text": "衣服"},
]


def chat(values):
    return {"model": MODEL["model"], "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(values)}}


def clear_language_caches():
    for name in ('_translation_language_detector', '_latin_language_issue'):
        cached = getattr(providers, name, None)
        if cached is not None:
            cached.cache_clear()


class VietnameseOutputTests(unittest.TestCase):
    def test_statistical_gate_rejects_real_french_fragments_and_confident_english(self):
        for text in ("vêtue d'une simple", 'robe bleue', "achetée avec l'argent", 'your shoes', 'Pour moi'):
            with self.subTest(text=text):
                self.assertFalse(providers.valid_translation('source', text))

    def test_statistical_gate_preserves_names_and_unaccented_vietnamese(self):
        for text in ('noi qui moi', 'Toi dang mac ao xanh.', 'Tu ai ma biet?', 'Tu ne, toi o day.',
                     'Henry Cavill', 'Robert Downey Junior', 'Jean de La Fontaine', 'Jean-Luc Picard',
                     'Will Smith and Tom Cruise', 'HʼHen Niê', 'moi', '007', '٠١٢'):
            with self.subTest(text=text):
                self.assertTrue(providers.valid_translation('source', text))

    def test_statistical_gate_preserves_vietnamese_address_after_a_name(self):
        for text in ('Ông Ramírez', 'Ông Ramírez à', 'Ông Ramírez ạ', 'Ông Ramírez ơi',
                     'Ông Ramírez nhé', 'Ông Ramírez nhỉ', 'Ông Ramírez nha'):
            with self.subTest(text=text):
                self.assertTrue(providers.valid_translation('source', text))

    def test_missing_language_detector_requires_setup_instead_of_accepting_latin(self):
        clear_language_caches()
        self.addCleanup(clear_language_caches)

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                return chat({'2269': 'Đây là nội dung kiểm tra thiết lập.'})
            return {}

        with patch.dict(sys.modules, {'lingua': None}), patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(RuntimeError, 'Thiết lập tự động'):
                providers.valid_translation('source', 'Đây là nội dung kiểm tra thiết lập.')
            with self.assertRaisesRegex(RuntimeError, 'Thiết lập tự động'):
                providers.OllamaTranslator({}).translate(SEGMENTS[:1], {}, lambda *_: None)

    def test_language_scores_are_cached_by_normalized_text_across_sources(self):
        clear_language_caches()
        self.addCleanup(clear_language_caches)
        detector = providers._translation_language_detector()
        calls = []

        def scores(text):
            calls.append(text)
            return detector.compute_language_confidence_values(text)

        wrapped = SimpleNamespace(compute_language_confidence_values=scores)
        with patch.object(providers, '_translation_language_detector', return_value=wrapped):
            self.assertTrue(providers.valid_translation('source one', 'Tôi đang thử bộ nhớ đệm.'))
            self.assertTrue(providers.valid_translation('source two', unicodedata.normalize('NFD', 'Tôi đang thử bộ nhớ đệm.')))
        self.assertEqual(calls, ['Tôi đang thử bộ nhớ đệm.'])

    def test_requested_schema_constrains_vietnamese_characters_before_sampling(self):
        payload = providers.OllamaTranslator({})._payload('qwen2.5:3b', 'cpu', SEGMENTS[:1], [], {}, {})
        pattern = payload['format']['properties']['2269']['pattern']
        for text in ('窒息', '衣', 'cảm thấy窒息', 'シャツ', '셔츠', 'áo Ь', 'áo α', 'áo مرحبا',
                     '"Áo xanh"', 'áo \\ xanh', 'Bạn có ý nghĩa với tôi.", "1215": "À partir de maintenant.'):
            with self.subTest(rejected=text):
                self.assertIsNone(re.fullmatch(pattern, text))
        for text in ('cảm thấy ngột ngạt...', 'HʼHen Niê', 'Jean-Luc Picard', 'Toi mac ao xanh.',
                     unicodedata.normalize('NFD', 'Tôi mặc áo.'), '012', '20 € / 50 ₫', '«', '“Áo xanh”', '[áo]'):
            with self.subTest(accepted=text):
                self.assertIsNotNone(re.fullmatch(pattern, text))

    def test_foreign_letters_are_invalid_even_inside_vietnamese(self):
        for text in ("穿著一件", "藍色的", "衣服", "Áo màu 藍色", "シャツ", "셔츠", "áo Ь", "áo α", "áo مرحبا"):
            with self.subTest(text=text):
                self.assertFalse(providers.valid_translation("穿著一件", text))

    def test_latin_names_numbers_and_unaccented_or_decomposed_vietnamese_are_valid(self):
        for text in ("mặc một chiếc", "màu xanh", "áo", "Toi dang mac ao xanh.",
                     unicodedata.normalize("NFD", "Tôi mặc áo màu xanh."), "Jean-Luc Picard", "007", "٠١٢",
                     "Đi cùng John Smith, lúc 20:26!", "Will Smith and Tom Cruise", "Tu ai ma biet?", "Tu ne, toi o day.",
                     "HʼHen Niê", '"Áo xanh" \\ màu xanh'):
            with self.subTest(text=text):
                self.assertTrue(providers.valid_translation("source", text))

    def test_obvious_full_english_and_french_phrases_are_not_vietnamese(self):
        for text in ("Where are you going?", "This is a blue shirt.", "I am wearing a blue shirt.",
                     "Je porte une chemise bleue.", "C'est une chemise bleue.", "« Ce dont tu as", "Je ne...",
                     "— Where are you going?"):
            with self.subTest(text=text):
                self.assertFalse(providers.valid_translation(text, text))

    def test_exact_french_source_echo_is_rejected_ignoring_case_and_punctuation(self):
        for source, text in (("qui comptent pour moi.", "qui comptent pour moi."),
                             ("À partir de maintenant", "À partir de maintenant"),
                             ("qui comptent pour moi.", "« QUI comptent pour MOI ! »")):
            with self.subTest(text=text):
                self.assertFalse(providers.valid_translation(source, text))

    def test_source_echo_check_preserves_vietnamese_names_and_ambiguous_fragments(self):
        for source, text in (("Tôi mặc áo màu xanh.", "Tôi mặc áo màu xanh."),
                             ("Tu ai ma biet?", "Tu ai ma biet?"),
                             ("noi qui moi", "noi qui moi"), ("Texte source", "noi qui moi"),
                             ("Jean Luc Picard", "Jean Luc Picard"), ("HʼHen Niê", "HʼHen Niê"),
                             ("moi", "moi"),
                             ("qui comptent pour moi.", "những điều quan trọng với tôi."),
                             ("À partir de maintenant", "Kể từ bây giờ")):
            with self.subTest(text=text):
                self.assertTrue(providers.valid_translation(source, text))

    def test_french_source_copies_are_excluded_from_previous_translation_context(self):
        segments = [
            {'id': '1212', 'start': 0.0, 'end': 1.0, 'text': 'qui comptent pour moi.'},
            {'id': '1213', 'start': 1.0, 'end': 2.0, 'text': 'À partir de maintenant'},
            {'id': '1214', 'start': 2.0, 'end': 3.0, 'text': "vous avez de l'importance"},
        ]
        prompts = []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                prompts.append(json.loads(payload['messages'][1]['content']))
                return chat({'1214': 'Bạn có ý nghĩa với tôi.'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({}).translate(
                segments, {}, lambda *_: None, target_id='1214',
                existing={'1212': 'qui comptent pour moi.', '1213': 'À partir de maintenant'},
            )
        self.assertEqual(result, {'1214': 'Bạn có ý nghĩa với tôi.'})
        self.assertEqual(prompts[0]['previous_translations'], {})

    def test_unsupported_target_is_rejected_before_provider_access(self):
        for target in ("en", "zh", "", None):
            with self.subTest(target=target), patch.object(providers, "ollama_request", side_effect=AssertionError("no provider access")):
                with self.assertRaisesRegex(ValueError, "vi|tiếng Việt"):
                    providers.OllamaTranslator({}).translate([], {"target_language": target}, lambda *_: None)

    def test_invalid_existing_script_is_retranslated_without_losing_valid_ids(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload["format"]["required"])
                return chat({"2269": "mặc một chiếc", "2270": "màu xanh"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({}).translate(
                SEGMENTS, {}, lambda *_: None,
                existing={"2269": "穿著一件", "2270": "màu 藍色", "2271": "áo"}, on_batch=saved.append,
            )
        self.assertEqual(requests, [["2269", "2270"]])
        self.assertEqual(saved, [{"2269": "mặc một chiếc", "2270": "màu xanh"}])
        self.assertEqual(result, {"2269": "mặc một chiếc", "2270": "màu xanh", "2271": "áo"})

    def test_retry_changes_prompt_and_only_retries_rejected_ids(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload)
                if len(requests) == 1:
                    return chat({"2269": "mặc một chiếc", "2270": "藍色的", "2271": "áo"})
                return chat({"2270": "màu xanh"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual([request["format"]["required"] for request in requests], [["2269", "2270", "2271"], ["2270"]])
        feedback = json.loads(requests[1]["messages"][1]["content"])["retry_feedback"]
        self.assertEqual(feedback["2270"]["attempt"], 2)
        self.assertIn("Latin", feedback["2270"]["reason"])
        self.assertEqual(feedback["2270"]["rejected_output"], "藍色的")
        self.assertEqual(saved, [{"2269": "mặc một chiếc", "2271": "áo"}, {"2270": "màu xanh"}])
        self.assertEqual(result, {"2269": "mặc một chiếc", "2270": "màu xanh", "2271": "áo"})

    def test_unchanged_qa_output_retries_only_that_id_and_saves_valid_sibling(self):
        bad_text = "vêtú d'une simple"
        segments = [dict(SEGMENTS[0], translation=bad_text, translation_error='QA: sai nghĩa'), SEGMENTS[1]]
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload['format']['required'])
                if len(requests) == 1:
                    return chat({'2269': bad_text, '2270': 'màu xanh'})
                return chat({'2269': bad_text})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(RuntimeError, '2269') as failure:
                providers.OllamaTranslator({}).translate(
                    segments, {}, lambda *_: None, existing={'2269': bad_text}, on_batch=saved.append,
                )
        self.assertEqual(requests, [['2269', '2270'], ['2269'], ['2269'], ['2269']])
        self.assertEqual(saved, [{'2270': 'màu xanh'}])
        self.assertEqual(failure.exception.failed_ids, ('2269',))
        self.assertIn('báo lỗi', failure.exception.reason)

    def test_content_exhaustion_carries_only_requested_failed_ids(self):
        for kind in ('json', 'truncated', 'invalid_output'):
            with self.subTest(kind=kind):
                calls = []

                def request(endpoint, payload=None, **_):
                    if endpoint == '/api/tags':
                        return {'models': [MODEL]}
                    if endpoint == '/api/chat':
                        calls.append(payload['format']['required'])
                        reply = chat({'2269': ''})
                        if kind == 'json':
                            reply['message']['content'] = '{'
                        if kind == 'truncated':
                            reply['done_reason'] = 'length'
                        return reply
                    return {}

                with patch.object(providers, 'ollama_request', side_effect=request):
                    with self.assertRaises(RuntimeError) as failure:
                        providers.OllamaTranslator({}).translate(SEGMENTS[:1], {}, lambda *_: None)
                self.assertEqual(calls, [['2269']] * 4)
                self.assertEqual(getattr(failure.exception, 'failed_ids', None), ('2269',))
                self.assertTrue(getattr(failure.exception, 'reason', None))

    def test_transport_and_memory_failures_are_not_content_exhaustion(self):
        for error in (providers.OllamaUnavailable('offline'), RuntimeError('out of memory'), RuntimeError('model runtime failure')):
            with self.subTest(error=error):
                calls = []

                def request(endpoint, payload=None, **_):
                    if endpoint == '/api/tags':
                        return {'models': [MODEL]}
                    if endpoint == '/api/chat':
                        calls.append(payload['format']['required'])
                        raise error
                    return {}

                with patch.object(providers, 'ollama_request', side_effect=request):
                    with self.assertRaises(RuntimeError) as failure:
                        providers.OllamaTranslator({}).translate(SEGMENTS[:1], {}, lambda *_: None)
                self.assertNotIsInstance(failure.exception, providers.TranslationContentExhausted)
                self.assertEqual(len(calls), 1 if 'memory' in str(error) else 4)

    def test_final_attempt_uses_vietnamese_source_only_and_preserves_committed_ids(self):
        segments = [
            {'id': '2135', 'start': 0.0, 'end': 1.0, 'text': 'Une autre phrase.'},
            {'id': '2136', 'start': 1.0, 'end': 2.0, 'text': 'Elle est là'},
            {'id': '2137', 'start': 2.0, 'end': 3.0, 'text': 'Encore une phrase.'},
        ]
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                if len(requests) == 1:
                    return chat({'2135': 'Một câu khác.', '2136': 'Elle est là', '2137': 'Thêm một câu nữa.'})
                if len(requests) < 4:
                    return chat({'2136': 'Elle est là'})
                return chat({'2136': 'Cô ấy ở đó.'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({}).translate(
                segments, {'style': 'Giọng kể ngắn', 'glossary': 'Marie = Marie'},
                lambda *_: None, on_batch=saved.append,
            )
        self.assertEqual([payload['format']['required'] for payload in requests],
                         [['2135', '2136', '2137'], ['2136'], ['2136'], ['2136']])
        normal_prompt = json.loads(requests[2]['messages'][1]['content'])
        self.assertTrue(normal_prompt['context_only'])
        self.assertTrue(normal_prompt['previous_translations'])
        final_prompt = json.loads(requests[3]['messages'][1]['content'])
        self.assertNotIn('context_only', final_prompt)
        self.assertNotIn('previous_translations', final_prompt)
        self.assertEqual(final_prompt['segments'], [{'id': '2136', 'text': 'Elle est là', 'seconds': 1.0}])
        self.assertEqual(final_prompt['style'], 'Giọng kể ngắn')
        self.assertEqual(final_prompt['glossary'], 'Marie = Marie')
        self.assertEqual(final_prompt['retry_feedback']['2136']['attempt'], 4)
        self.assertNotIn('rejected_output', final_prompt['retry_feedback']['2136'])
        self.assertIn('TIẾNG VIỆT', requests[3]['messages'][0]['content'])
        self.assertEqual(saved, [{'2135': 'Một câu khác.', '2137': 'Thêm một câu nữa.'}, {'2136': 'Cô ấy ở đó.'}])
        self.assertEqual(result, {'2135': 'Một câu khác.', '2136': 'Cô ấy ở đó.', '2137': 'Thêm một câu nữa.'})

    def test_same_bad_single_id_gets_four_different_bounded_retry_prompts(self):
        requests, saved, logs = [], [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload)
                return chat({"2269": "穿" * 10000})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            with self.assertRaisesRegex(RuntimeError, "2269.*Latin"):
                providers.OllamaTranslator({}).translate(SEGMENTS[:1], {}, lambda _, message: logs.append(message), on_batch=saved.append)
        self.assertEqual(len(requests), 4)
        self.assertEqual(len({request["messages"][1]["content"] for request in requests}), 4)
        for attempt, request_payload in enumerate(requests[1:], 2):
            feedback = json.loads(request_payload["messages"][1]["content"])["retry_feedback"]["2269"]
            self.assertEqual(feedback["attempt"], attempt)
            if attempt < 4:
                self.assertLessEqual(len(feedback["rejected_output"]), 240)
            else:
                self.assertNotIn('rejected_output', feedback)
        self.assertEqual(saved, [])
        self.assertFalse(any("穿" in message for message in logs))


class VietnameseSpeechGuardTests(unittest.TestCase):
    def test_synthesis_does_not_infer_a_source_from_the_translated_text(self):
        samples = np.array([0.0, 0.25, -0.25, 0.0], dtype=np.float32)
        for text in ('noi qui moi', 'Tôi nói: qui pour moi.'):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
                inputs = []

                def infer(value, **_):
                    inputs.append(value)
                    return samples

                speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
                speech.tts = SimpleNamespace(infer=infer, sample_rate=48000)
                destination = Path(temp) / 'audio.wav'
                speech.synthesize(text, '', destination)
                self.assertEqual(inputs, [text])
                actual, rate = sf.read(destination, dtype='float32')
                self.assertEqual(rate, 48000)
                np.testing.assert_array_equal(actual, samples)

    def test_exact_failed_cjk_rows_never_load_a_model_or_write_audio(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            destination = Path(temp) / "audio.wav"
            for text in ("穿著一件", "藍色的", "衣服", "Áo màu 藍色"):
                with self.subTest(text=text), patch.object(speech, "_load", side_effect=AssertionError("must stay unloaded")):
                    with self.assertRaisesRegex(ValueError, "tiếng Việt.*Latin"):
                        speech.synthesize(text, "", destination)
            self.assertIsNone(speech.tts)
            self.assertFalse(destination.exists())

    def test_unicode_decimal_digits_are_preserved_for_sdk_normalization_and_inference(self):
        from vieneu_utils.phonemize_text import normalize_to_chunks_v3_with_gaps
        cases = (("٠١٢", "012"), ("१२३", "123"),
                 ("Tôi có ٣ chiếc áo, giá １２ đồng.", "Tôi có 3 chiếc áo, giá 12 đồng."))
        samples = np.array([0.0, 0.25, -0.25, 0.0], dtype=np.float32)
        for text, spoken_text in cases:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
                inputs = []

                def infer(value, **_):
                    inputs.append(value)
                    return samples

                speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
                speech.tts = SimpleNamespace(infer=infer, sample_rate=48000)
                destination = Path(temp) / "audio.wav"
                with patch("vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps",
                           wraps=normalize_to_chunks_v3_with_gaps) as normalize:
                    speech.synthesize(text, "", destination)
                normalize.assert_called_once_with(spoken_text)
                self.assertEqual(inputs, [spoken_text])
                actual, rate = sf.read(destination, dtype="float32")
                self.assertEqual(rate, 48000)
                np.testing.assert_array_equal(actual, samples)

    def test_sdk_normalizer_is_consulted_even_for_latin_input(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            with patch("vieneu_utils.phonemize_text.normalize_to_chunks_v3_with_gaps", return_value=([], [])), \
                 patch.object(speech, "_load", side_effect=AssertionError("must stay unloaded")):
                with self.assertRaisesRegex(ValueError, "chuẩn hóa.*trống|trống.*chuẩn hóa"):
                    speech.synthesize("Xin chào.", "", Path(temp) / "audio.wav")


if __name__ == "__main__":
    unittest.main()
