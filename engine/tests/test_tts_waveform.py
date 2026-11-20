import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf

from dubbing import providers


class TtsWaveformTests(unittest.TestCase):
    def test_rejects_nonspoken_text_before_loading_a_model(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({}, Path(temp), lambda *_: None)
            for text in ("«", "...", "!", " \n ", "🎵"):
                with self.subTest(text=text), patch.object(speech, "_load", side_effect=AssertionError("model must stay unloaded")):
                    with self.assertRaisesRegex(ValueError, "chữ hoặc số"):
                        speech.synthesize(text, "", Path(temp) / "output.wav")
            self.assertIsNone(speech.tts)
            self.assertFalse((Path(temp) / "output.wav").exists())

    def test_invalid_waveforms_report_shape_size_and_nonfinite_count(self):
        cases = [
            (np.array([], dtype=np.float32), "(0,)", 0, 0),
            (np.zeros((2, 2), dtype=np.float32), "(2, 2)", 4, 0),
            (np.array([0.0, np.nan, np.inf], dtype=np.float32), "(3,)", 3, 2),
        ]
        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            for samples, shape, size, nonfinite in cases:
                with self.subTest(shape=shape, nonfinite=nonfinite):
                    speech = providers.VieNeuSpeech({"tts_device": "cpu"}, Path(temp), lambda *_: None)
                    speech.tts = SimpleNamespace(infer=lambda *_, **__: samples, sample_rate=48000)
                    speech.device = "cpu"
                    destination = Path(temp) / "invalid.wav"
                    with self.assertRaises(RuntimeError) as failure:
                        speech.synthesize("Xin chào.", "Hải Đăng", destination)
                    message = str(failure.exception)
                    self.assertIn(f"shape={shape}", message)
                    self.assertIn(f"size={size}", message)
                    self.assertIn(f"nonfinite={nonfinite}", message)
                    self.assertFalse(destination.exists())

    def test_valid_unicode_text_writes_the_model_waveform_at_its_sample_rate(self):
        samples = np.array([0.0, 0.25, -0.25, 0.0], dtype=np.float32)
        inputs = []

        def infer(text, **kwargs):
            inputs.append((text, kwargs))
            return samples

        with tempfile.TemporaryDirectory() as temp, patch.dict(providers.os.environ):
            speech = providers.VieNeuSpeech({"tts_device": "cpu"}, Path(temp), lambda *_: None)
            speech.tts = SimpleNamespace(infer=infer, sample_rate=48000)
            speech.device = "cpu"
            destination = Path(temp) / "valid.wav"
            speech.synthesize("Xin chào ٠١٢", "Hải Đăng", destination)
            actual, rate = sf.read(destination, dtype="float32")
        self.assertEqual(inputs, [("Xin chào 012", {"voice": "Hải Đăng", "apply_watermark": False})])
        self.assertEqual(rate, 48000)
        np.testing.assert_array_equal(actual, samples)


if __name__ == "__main__":
    unittest.main()
