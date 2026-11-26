import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dubbing import providers
from dubbing.asr_chunks import ASRChunks


class ASRResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.wav = self.root / 'source.wav'
        # Small sample rate keeps the 250-second fixture under a megabyte.
        with wave.open(str(self.wav), 'wb') as audio:
            audio.setparams((1, 2, 1000, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes(250_000 * 2))
        self.weights = self.root / 'models' / 'whisper' / 'small'
        self.weights.mkdir(parents=True)
        for name in (*providers.WHISPER_FILES, 'vocabulary.txt'):
            (self.weights / name).write_bytes(b'fixture')
        self.path = self.root / '03-transcript' / 'asr.checkpoint.json'
        self.calls = []
        self.models = []
        fixture = self

        class Whisper:
            def __init__(self, *_, **__):
                fixture.models.append(self)

            def transcribe(self, wav, **_):
                with wave.open(str(wav)) as audio:
                    length = audio.getnframes() / audio.getframerate()
                fixture.calls.append(length)
                index = len(fixture.calls) - 1
                # Both windows recognize the boundary phrase. It belongs once.
                values = [
                    [(1, 2, 'First'), (119, 121, 'Boundary')],
                    [(1, 3, 'Boundary'), (5, 6, 'Second')],
                    [],
                ][index]
                return iter(SimpleNamespace(start=start, end=end, text=text,
                    avg_logprob=-1.2, no_speech_prob=.1, compression_ratio=1.0)
                    for start, end, text in values), SimpleNamespace(language='en', language_probability=.99)

        patch.dict(sys.modules, {'faster_whisper': SimpleNamespace(WhisperModel=Whisper)}).start()
        self.addCleanup(patch.stopall)

    def transcribe(self, **kwargs):
        return providers.transcribe(self.wav, {'asr_device': 'cpu', 'whisper_model': 'small'}, 'auto', self.root,
                                    lambda *_: None, checkpoint_path=self.path, **kwargs)

    def test_interrupted_chunks_resume_with_absolute_times_and_final_ids(self):
        def pause(completed, total):
            if completed == 1:
                raise InterruptedError('pause')
        with self.assertRaises(InterruptedError):
            self.transcribe(on_partial=pause)
        self.assertEqual(len(self.calls), 1)
        result = self.transcribe()
        self.assertEqual(self.calls, [122, 124, 12])
        self.assertEqual(len(self.models), 2)
        self.assertEqual([(item['id'], item['start'], item['end'], item['text']) for item in result],
                         [('1', 1, 2, 'First'), ('2', 119, 121, 'Boundary'), ('3', 123, 124, 'Second')])
        self.assertIn('asr_warning', result[0])
        self.assertEqual(result[0]['asr_metadata']['avg_logprob'], -1.2)
        self.assertEqual(self.transcribe(), result)
        self.assertEqual(len(self.models), 2)  # Complete checkpoints load without a model.

    def test_source_and_model_identity_changes_discard_old_chunks(self):
        self.transcribe()
        for target in (self.wav, self.weights / 'model.bin'):
            self.calls.clear()
            if target == self.wav:
                with target.open('r+b') as stream:
                    stream.seek(44)
                    stream.write(b'\x01\x00')
            else:
                target.write_bytes(b'new weights')
            self.transcribe()
            self.assertEqual(self.calls, [122, 124, 12])

    def test_cancellation_does_not_commit_half_decoded_chunk(self):
        def cancel():
            raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError):
            self.transcribe(checkpoint=cancel)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.calls, [])

    def test_boundary_jitter_cannot_drop_dialogue_from_both_windows(self):
        chunks = ASRChunks(self.wav, self.weights, providers.WHISPER_FILES, [], self.path)
        class Model:
            calls = 0
            def transcribe(self, *_args, **_kwargs):
                rows = [[(119, 121, 'Boundary')], [(1, 2.9, 'Boundary')], []][self.calls]
                self.calls += 1
                return iter(SimpleNamespace(start=a, end=b, text=text) for a, b, text in rows), SimpleNamespace(language='en', language_probability=1)
        result = chunks.run(Model(), None, lambda *_: None)
        self.assertEqual([row['text'] for row in result], ['Boundary'])

    def test_same_window_overlapping_repetitions_are_preserved(self):
        chunks = ASRChunks(self.wav, self.weights, providers.WHISPER_FILES, [], self.path)
        chunks.chunks = [[{'start': 10, 'end': 11, 'text': 'Yes'}, {'start': 10.5, 'end': 11.5, 'text': 'Yes'}]]
        self.assertEqual(len(chunks.result()), 2)


if __name__ == '__main__':
    unittest.main()
