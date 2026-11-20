import json
import unittest
from unittest.mock import patch

from dubbing import providers


MODEL = {"model": "qwen2.5:3b", "name": "qwen2.5:3b", "size": 1900000000,
         "digest": "local", "details": {"format": "gguf", "family": "qwen2"}}
SEGMENTS = [
    {"id": "1", "start": 0.0, "end": 1.0, "text": "你好，丽娜。"},
    {"id": "2", "start": 1.2, "end": 2.4, "text": "Where are you going?"},
]


def chat(values):
    return {"model": MODEL["model"], "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(values)}}


class TranslationSpeechValidationTests(unittest.TestCase):
    def test_punctuation_only_response_retries_only_the_bad_id(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload["format"]["required"])
                if len(requests) == 1:
                    return chat({"1": "Chào Lina.", "2": "«"})
                self.assertEqual(saved, [{"1": "Chào Lina."}])
                return chat({"2": "Bạn đi đâu?"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({}).translate(
                SEGMENTS, {}, lambda *_: None, on_batch=saved.append,
            )
        self.assertEqual(requests, [["1", "2"], ["2"]])
        self.assertEqual(saved, [{"1": "Chào Lina."}, {"2": "Bạn đi đâu?"}])
        self.assertEqual(result, {"1": "Chào Lina.", "2": "Bạn đi đâu?"})

    def test_resume_retranslates_only_punctuation_for_a_spoken_source(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload["format"]["required"])
                return chat({"1": "Chào Lina."})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({}).translate(
                SEGMENTS, {}, lambda *_: None,
                existing={"1": "«", "2": "Bản sửa tay"}, on_batch=saved.append,
            )
        self.assertEqual(requests, [["1"]])
        self.assertEqual(saved, [{"1": "Chào Lina."}])
        self.assertEqual(result, {"1": "Chào Lina.", "2": "Bản sửa tay"})

    def test_repeated_punctuation_fails_without_checkpointing_it(self):
        requests, saved = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requests.append(payload["format"]["required"])
                return chat({"1": "Chào Lina.", "2": "..."}) if len(requests) == 1 else chat({"2": "!"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            with self.assertRaisesRegex(RuntimeError, "Dịch đoạn 2 thất bại"):
                providers.OllamaTranslator({}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(requests, [["1", "2"], ["2"], ["2"], ["2"]])
        self.assertEqual(saved, [{"1": "Chào Lina."}])

    def test_nonspoken_source_may_keep_a_nonempty_punctuation_translation(self):
        segments = [{"id": "1", "start": 0.0, "end": 1.0, "text": "..."}]
        with patch.object(providers, "ollama_request", side_effect=AssertionError("saved punctuation is valid")):
            result = providers.OllamaTranslator({}).translate(
                segments, {}, lambda *_: None, existing={"1": "«"},
            )
        self.assertEqual(result, {"1": "«"})

    def test_unicode_letters_and_numbers_are_spoken_content(self):
        for text, translation in (("Ừ", "Ừ"), ("你好", "Xin chào"), ("٠١٢", "٠١٢"), ("2026", "2026")):
            with self.subTest(text=text):
                self.assertTrue(providers.contains_speech(text))
                segments = [{"id": "1", "start": 0.0, "end": 1.0, "text": text}]
                with patch.object(providers, "ollama_request", side_effect=AssertionError("valid text should resume")):
                    result = providers.OllamaTranslator({}).translate(
                        segments, {}, lambda *_: None, existing={"1": translation},
                    )
                self.assertEqual(result, {"1": translation})


if __name__ == "__main__":
    unittest.main()
