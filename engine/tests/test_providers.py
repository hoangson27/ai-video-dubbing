import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dubbing import providers


SEGMENTS = [
    {"id": "1", "start": 0.0, "end": 1.0, "text": "你好，丽娜。"},
    {"id": "2", "start": 1.2, "end": 2.4, "text": "Where are you going?"},
]
MODEL = {"model": "qwen2.5:3b", "name": "qwen2.5:3b", "size": 1900000000,
         "digest": "local", "details": {"format": "gguf", "family": "qwen2"}}


def chat(translations):
    return {"model": MODEL["model"], "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(translations)}}


class TranslationTests(unittest.TestCase):
    def test_translation_sampling_prevents_unpenalized_repetition_and_allows_override(self):
        for settings, expected in (({}, 1.05), ({'translation_repeat_penalty': 1.1}, 1.1)):
            with self.subTest(settings=settings):
                payload = providers.OllamaTranslator({'ollama_model': MODEL['name'], **settings})._payload(MODEL['name'], 'auto', SEGMENTS, [], {})
                self.assertEqual(payload['options']['repeat_penalty'], expected)
                self.assertEqual(payload['options']['temperature'], 0)
                self.assertEqual(payload['format']['required'], ['1', '2'])

    def test_invalid_repeat_penalty_is_rejected_before_contacting_model(self):
        for value in (True, None, '1.1', [], 0, -1, float('nan'), float('inf')):
            with self.subTest(value=value), patch.object(providers, 'ollama_request') as request:
                with self.assertRaises(ValueError):
                    providers.OllamaTranslator({'translation_repeat_penalty': value}).translate(SEGMENTS, {}, lambda *_: None)
                request.assert_not_called()

    def test_custom_sampling_identity_changes_without_discarding_default_checkpoints(self):
        with patch.object(providers, 'ollama_models', return_value=[MODEL]):
            default = providers.translation_identity({})
            self.assertEqual(providers.translation_identity({'translation_repeat_penalty': 1.05}), default)
            self.assertNotEqual(providers.translation_identity({'translation_repeat_penalty': 1.1}), default)

    def test_repeat_abort_is_explained_without_retrying_or_exposing_body(self):
        requests, logs = [], []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                raise providers.OllamaHTTPError(500, b'{"error":"prediction aborted, token repeat limit reached; private content"}')
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda _, message: logs.append(message))
        self.assertEqual(len(requests), 1)
        self.assertEqual(result, {'1': '', '2': ''})
        self.assertTrue(all('lặp token' in issue for issue in result.issues.values()))
        self.assertEqual(result.receipts[0]['response']['status'], 500)
        self.assertIn('private content', result.receipts[0]['response']['detail'])
        self.assertFalse(any('private content' in message for message in logs))

    def test_resume_reuses_existing_strings_and_requests_only_missing_values(self):
        saved = []
        requested = []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                requested.append(payload["format"]["required"])
                prompt = json.loads(payload["messages"][1]["content"])
                self.assertEqual(prompt['context'], [{"id": "1", "text": SEGMENTS[0]['text'], "translation": "Bản sửa tay"}])
                self.assertEqual(payload["options"]["temperature"], 0)
                self.assertEqual(payload["format"]["properties"]["2"], {"type": "string"})
                return chat({"2": "Bạn đi đâu?"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                SEGMENTS, {}, lambda *_: None,
                existing={"1": "Bản sửa tay", "2": None, "unknown": "ignored"}, on_batch=saved.append,
            )
        self.assertEqual(requested, [["2"]])
        self.assertEqual(saved, [{"2": "Bạn đi đâu?"}])
        self.assertEqual(result, {"1": "Bản sửa tay", "2": "Bạn đi đâu?"})

    def test_complete_resume_needs_no_ollama(self):
        with patch.object(providers, "ollama_request", side_effect=AssertionError("should use saved IDs")):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                SEGMENTS, {}, lambda *_: None, existing={"1": "Một", "2": "Hai"},
            )
        self.assertEqual(result, {"1": "Một", "2": "Hai"})

    def test_completed_batch_survives_a_later_batch_technical_failure_without_retry(self):
        saved = {}
        requests = []
        logs = []
        segments = [{"id": str(index), "start": index, "end": index + 1, "text": "Bonjour."} for index in range(9)]
        first_batch = {str(index): f"Việt {index}" for index in range(8)}

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint != "/api/chat":
                return {}
            requests.append(payload["format"]["required"])
            if len(requests) == 1:
                response = chat(first_batch)
                response.update(prompt_eval_count=123, eval_count=17, total_duration=9000000)
                return response
            self.assertEqual(saved, first_batch)
            self.assertEqual(payload["format"]["required"], ["8"])
            raise RuntimeError('transport failure')

        with patch.object(providers, "ollama_request", side_effect=request), patch.object(providers.time, "sleep"):
            with self.assertRaisesRegex(RuntimeError, "8"):
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(
                    segments, {}, lambda level, message: logs.append(message), on_batch=saved.update,
                )
        self.assertEqual(saved, first_batch)
        self.assertEqual(requests, [[str(index) for index in range(8)], ["8"]])
        self.assertTrue(any("8/9" in message for message in logs))
        self.assertTrue(any("123" in message and "17" in message for message in logs))
        self.assertFalse(any(SEGMENTS[0]["text"] in message for message in logs))

    def test_callback_pause_propagates_without_another_chat(self):
        class Paused(RuntimeError):
            pass

        saved = {}
        chats = []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                chats.append(payload)
                return chat({"1": "Chào Lina.", "2": ""})
            return {}

        def checkpoint(values):
            saved.update(values)
            raise Paused("pause after saving")

        with patch.object(providers, "ollama_request", side_effect=request):
            with self.assertRaises(Paused):
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, on_batch=checkpoint)
        self.assertEqual(saved, {"1": "Chào Lina.", "2": ""})
        self.assertEqual(len(chats), 1)

    def test_empty_group_is_saved_without_split_or_second_request(self):
        segments = [{"id": str(i), "start": i, "end": i + 1, "text": f"Line {i}"} for i in range(1, 5)]
        requests = []
        saved = []

        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint != "/api/chat":
                return {}
            ids = payload["format"]["required"]
            requests.append(ids)
            if len(ids) == 4:
                return chat({key: "" for key in ids})
            return chat({key: f"Câu {key}" for key in reversed(ids)})

        with patch.object(providers, "ollama_request", side_effect=request), patch.object(providers.time, "sleep"):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(segments, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(requests, [["1", "2", "3", "4"]])
        self.assertEqual(result, {"1": "", "2": "", "3": "", "4": ""})
        self.assertEqual(saved, [{"1": "", "2": "", "3": "", "4": ""}])

    def test_duplicate_or_nonobject_json_is_flagged_after_one_request(self):
        for content in ('{"1":"Good","1":"Duplicate","2":"Good"}', '["Good", "Other"]'):
            with self.subTest(content=content):
                saved = []
                response = chat({})
                response["message"]["content"] = content
                requests = []

                def request(endpoint, payload=None, **_):
                    if endpoint == "/api/tags":
                        return {"models": [MODEL]}
                    if endpoint == "/api/chat":
                        requests.append(payload)
                        return response
                    return {}

                with patch.object(providers, "ollama_request", side_effect=request), patch.object(providers.time, "sleep"):
                    result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
                self.assertEqual(result, {'1': '', '2': 'Good'} if content.startswith('{') else {'1': '', '2': ''})
                self.assertEqual(len(saved), 1)
                self.assertEqual(set(result.issues), {'1', '2'})
                self.assertEqual(saved[0].issues, result.issues)
                self.assertEqual(len(requests), 1)

    def test_extra_ids_are_ignored_while_requested_strings_are_saved(self):
        saved, requests = [], []

        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                return chat({'1': '你好', '2': ' robe bleue ', '99': 'extra'})
            return {}

        with patch.object(providers, 'ollama_request', side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, on_batch=saved.append)
        self.assertEqual(result, {'1': '你好', '2': ' robe bleue '})
        self.assertEqual(saved, [result])
        self.assertEqual(len(requests), 1)

    def test_timing_logs_do_not_expose_provider_error_body(self):
        logs = []
        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                raise RuntimeError("HTTP failure: " + SEGMENTS[0]["text"])
            return {}
        with patch.object(providers, "ollama_request", side_effect=request), patch.object(providers.time, "sleep"):
            with self.assertRaises(RuntimeError) as failure:
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda level, message: logs.append(message))
        self.assertNotIn(SEGMENTS[0]["text"], str(failure.exception))
        self.assertFalse(any(SEGMENTS[0]["text"] in message for message in logs))

    def test_http_failure_exposes_status_and_resume_guidance_without_body_or_retry(self):
        logs, requests = [], []
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                requests.append(payload)
                connection = providers.http.client.HTTPConnection('127.0.0.1', 11434)
                connection.request('POST', '/api/chat')
                response = connection.getresponse()
                raise providers.OllamaHTTPError(response.status, response.read())
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request), \
             patch.object(providers.http.client, 'HTTPConnection') as transport:
            response = transport.return_value.getresponse.return_value
            response.status = 500
            response.read.return_value = json.dumps({'error': 'private ' + SEGMENTS[0]['text']}).encode()
            with self.assertRaisesRegex(RuntimeError, 'HTTP 500') as failure:
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda level, message: logs.append(message))
        self.assertEqual(len(requests), 1)
        self.assertIn('tiếp tục', str(failure.exception).lower())
        self.assertNotIn(SEGMENTS[0]['text'], str(failure.exception))
        self.assertFalse(any(SEGMENTS[0]['text'] in line for line in logs))

    def test_http_transport_retains_private_detail_and_status_for_diagnosis(self):
        with patch.object(providers.http.client, 'HTTPConnection') as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 500
            response.read.return_value = b'{"error":"runner failed with private content"}'
            with self.assertRaises(providers.OllamaHTTPError) as failure:
                providers.ollama_request('/api/chat', {})
        self.assertEqual(failure.exception.status, 500)
        self.assertIn('runner failed', failure.exception.detail)
        self.assertNotIn('private content', str(failure.exception))

    def test_http_out_of_memory_stays_classified_without_exposing_body(self):
        def request(endpoint, payload=None, **_):
            if endpoint == '/api/tags':
                return {'models': [MODEL]}
            if endpoint == '/api/chat':
                raise providers.OllamaHTTPError(500, b'{"error":"out of memory; private content"}')
            return {}
        with patch.object(providers, 'ollama_request', side_effect=request):
            with self.assertRaisesRegex(RuntimeError, 'không đủ bộ nhớ.*HTTP 500') as failure:
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None)
        self.assertNotIn('private content', str(failure.exception))

    def test_identity_includes_local_digest_and_prompt_and_retains_explicit_7b(self):
        model = dict(MODEL, model="qwen2.5:7b", name="qwen2.5:7b", digest="sha256:seven")
        with patch.object(providers, "ollama_models", return_value=[model]):
            identity = providers.translation_identity({"ollama_model": "qwen2.5:7b"})
        self.assertEqual(identity["provider"], "ollama")
        self.assertEqual(identity["model"], "qwen2.5:7b")
        self.assertEqual(identity["digest"], "sha256:seven")
        self.assertEqual(identity['prompt_version'], 'vi-dubbing-3')

    def test_identity_is_stable_without_installed_ollama(self):
        with patch.object(providers, "ollama_models", side_effect=providers.OllamaUnavailable("missing")):
            identity = providers.translation_identity({})
        self.assertEqual(identity["model"], providers.OLLAMA_DEFAULT_MODEL)
        self.assertIsNone(identity["digest"])

    def test_identity_resolves_an_untagged_listing_as_latest(self):
        model = {"name": "example/translator", "size": 10, "digest": "sha256:local"}
        with patch.object(providers, "ollama_models", return_value=[model]):
            identity = providers.translation_identity({"ollama_model": "example/translator:latest"})
        self.assertEqual(identity["digest"], "sha256:local")

    def test_stage_device_overrides_old_global_mode_for_ollama(self):
        options = []
        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                options.append(payload["options"])
                return chat({"1": "Một", "2": "Hai"})
            return {}
        with patch.object(providers, "ollama_request", side_effect=request):
            providers.OllamaTranslator({"ollama_model": MODEL['name'], "hardware_mode": "gpu", "translation_device": "cpu"}).translate(
                SEGMENTS, {}, lambda *_: None,
            )
        self.assertEqual(options[0]["num_gpu"], 0)

    def test_reordered_reply_preserves_id_association_in_one_request(self):
        translations = {"2": "Bạn đi đâu?", "1": "Chào Lina."}
        responses = [{"models": [MODEL]}, chat(translations), {}]
        with patch.object(providers, "ollama_request", side_effect=responses) as request:
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None)
        self.assertEqual(result, translations)
        self.assertEqual(len([call for call in request.call_args_list if call.args[0] == '/api/chat']), 1)

    def test_single_segment_has_adjacent_context_and_only_its_id(self):
        def request(endpoint, payload=None, **_):
            if endpoint == "/api/tags":
                return {"models": [MODEL]}
            if endpoint == "/api/chat":
                self.assertEqual(payload["format"]["required"], ["2"])
                self.assertIn(SEGMENTS[0]["text"], payload["messages"][1]["content"])
                return chat({"2": "Cậu định đi đâu?"})
            return {}

        with patch.object(providers, "ollama_request", side_effect=request):
            result = providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None, target_id="2")
        self.assertEqual(result, {"2": "Cậu định đi đâu?"})

    def test_rejects_cloud_model_before_submitting_transcript(self):
        remote = dict(MODEL, remote_model="remote-qwen", remote_host="https://ollama.com")
        with patch.object(providers, "ollama_request", return_value={"models": [remote]}) as request:
            with self.assertRaisesRegex(RuntimeError, "local"):
                providers.OllamaTranslator({'ollama_model': 'qwen2.5:3b'}).translate(SEGMENTS, {}, lambda *_: None)
        request.assert_called_once()


class WhisperTests(unittest.TestCase):
    def test_project_runtime_is_loaded_before_cuda_libraries(self):
        calls = []
        runtime = SimpleNamespace(load=lambda directory: calls.append(('local', directory)))
        ct2 = SimpleNamespace(get_cuda_device_count=lambda: 1, get_supported_compute_types=lambda _: {'float16'})
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, {'dubbing.gpu_runtime': runtime, 'ctranslate2': ct2}), \
             patch.object(providers.ctypes, 'WinDLL', side_effect=lambda name, **_: calls.append(('dll', name))):
            directory = Path(temp)
            self.assertEqual(providers.whisper_cuda(directory), (1, ''))
            self.assertEqual(calls[0], ('local', directory))

    def test_missing_project_runtime_does_not_fall_through_to_global_cuda_libraries(self):
        def missing(_):
            raise FileNotFoundError('missing runtime')
        runtime = SimpleNamespace(load=missing)
        ct2 = SimpleNamespace(get_cuda_device_count=lambda: 1, get_supported_compute_types=lambda _: {'float16'})
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, {'dubbing.gpu_runtime': runtime, 'ctranslate2': ct2}), \
             patch.object(providers.ctypes, 'WinDLL') as loader:
            count, reason = providers.whisper_cuda(Path(temp))
        self.assertEqual(count, 1)
        self.assertIn('Thiết lập', reason)
        loader.assert_not_called()

    def test_turbo_uses_low_memory_cuda_precision(self):
        self.assertEqual(self._transcribe("gpu", None, whisper_model="large-v3-turbo"), [
            {"id": "1", "start": 1.2, "end": 3.4, "text": "你好"},
        ])

    def test_asr_device_overrides_old_global_gpu(self):
        self.assertEqual(self._transcribe("gpu", RuntimeError("must not use GPU"), asr_device="cpu"), [
            {"id": "1", "start": 1.2, "end": 3.4, "text": "你好"},
        ])

    def test_auto_falls_back_when_lazy_transcription_cannot_load_cuda(self):
        self.assertEqual(self._transcribe("auto", RuntimeError("Library cublas64_12.dll is not found")), [
            {"id": "1", "start": 1.2, "end": 3.4, "text": "你好"},
        ])

    def test_auto_surfaces_out_of_memory(self):
        with self.assertRaisesRegex(RuntimeError, "out of memory"):
            self._transcribe("auto", RuntimeError("CUDA failed with error out of memory"))

    def test_forced_gpu_does_not_fall_back(self):
        with self.assertRaisesRegex(RuntimeError, "cublas64_12.dll"):
            self._transcribe("gpu", RuntimeError("Library cublas64_12.dll is not found"))

    def _transcribe(self, mode, error, **devices):
        model_name = devices.get("whisper_model", "small")

        class Whisper:
            def __init__(self, model_path, device, compute_type, local_files_only):
                self.device = device
                assert local_files_only and Path(model_path).name == model_name
                expected = "int8_float16" if device == "cuda" and model_name in ("large-v3-turbo", "turbo") else "float16" if device == "cuda" else "int8"
                assert compute_type == expected, (compute_type, expected)

            def transcribe(self, wav, language, vad_filter):
                def run():
                    if self.device == "cuda" and error is not None:
                        raise error
                    yield SimpleNamespace(start=1.2, end=3.4, text=" 你好 ")
                return run(), SimpleNamespace(language="zh", language_probability=0.98)

        with tempfile.TemporaryDirectory() as temp, patch.object(providers, "whisper_cuda", return_value=(1, "")) as cuda_probe, \
             patch.dict(sys.modules, {
                 "faster_whisper": SimpleNamespace(WhisperModel=Whisper),
                 "ctranslate2": SimpleNamespace(get_supported_compute_types=lambda _: {"float16", "int8_float16"}),
             }), patch.dict(providers.os.environ):
            data_dir = Path(temp)
            weights = data_dir / "models" / "whisper" / model_name
            weights.mkdir(parents=True)
            for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
                (weights / name).write_bytes(b"fixture")
            result = providers.transcribe(data_dir / "source.wav", {"hardware_mode": mode, "whisper_model": model_name, **devices}, "auto", data_dir, lambda *_: None)
            if providers.device_mode({"hardware_mode": mode, **devices}, "asr") != "cpu":
                cuda_probe.assert_called_once_with(data_dir)
            return result


class VieNeuTests(unittest.TestCase):
    def test_tts_device_overrides_global_mode_and_model_stays_lazy(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(providers.VieNeuSpeech, "_load", side_effect=AssertionError("lazy")):
            speech = providers.VieNeuSpeech({"hardware_mode": "gpu", "tts_device": "cpu"}, Path(temp), lambda *_: None)
        self.assertEqual(speech.mode, "cpu")
        self.assertIsNone(speech.tts)

    def test_first_available_voice_matches_model_default(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            sdk = directory / "sdk"
            sdk.mkdir()
            presets = sdk / "voices_v3_turbo.json"
            presets.write_text(json.dumps({
                "default_voice": "Hải Đăng",
                "presets": {
                    "Trúc Ly": {"speaker_emb": [0.1] * 192},
                    "Hải Đăng": {"speaker_emb": [0.2] * 192},
                },
            }), encoding="utf-8")
            distribution = SimpleNamespace(locate_file=lambda _: presets)
            with patch.object(providers.metadata, "distribution", return_value=distribution):
                voices = providers.list_tts_voices(directory)
        self.assertEqual([item["id"] for item in voices], ["Hải Đăng", "Trúc Ly"])

    def test_rejects_modified_openmoss_custom_code(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            model = data_dir / "models" / "vieneu"
            codec = data_dir / "models" / "vieneu-codec-gpu"
            (model / "update").mkdir(parents=True)
            codec.mkdir(parents=True)
            for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "model.safetensors"):
                (model / "update" / name).write_text("{}", encoding="utf-8")
            (model / "speaker_encoder.onnx").write_bytes(b"fixture")
            for name in (
                "config.json", "configuration_moss_audio_tokenizer.py", "modeling_moss_audio_tokenizer.py",
                "model-00001-of-00001.safetensors", "model.safetensors.index.json",
            ):
                (codec / name).write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "OpenMOSS"):
                providers.tts_gpu_weights(model, data_dir)


if __name__ == "__main__":
    unittest.main()
