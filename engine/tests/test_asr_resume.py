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
        self.unloads = []
        self.languages = []
        fixture = self

        class Whisper:
            def __init__(self, *_, device, **__):
                self.device = device
                self.model = SimpleNamespace(unload_model=lambda: fixture.unloads.append(device))
                fixture.models.append(self)

            def transcribe(self, wav, *, language, vad_filter):
                with wave.open(str(wav)) as audio:
                    length = audio.getnframes() / audio.getframerate()
                fixture.calls.append(length)
                fixture.languages.append(language)
                # Both windows recognize the boundary phrase. It belongs once.
                values = {
                    122: [(1, 2, 'First'), (119, 121, 'Boundary')],
                    124: [(1, 3, 'Boundary'), (5, 6, 'Second')],
                    12: [],
                    250: [(1, 2, 'First')],
                }[length]
                return iter(SimpleNamespace(start=start, end=end, text=text,
                    avg_logprob=-1.2, no_speech_prob=.1, compression_ratio=1.0)
                    for start, end, text in values), SimpleNamespace(language='en', language_probability=.99)

        patch.dict(sys.modules, {'faster_whisper': SimpleNamespace(WhisperModel=Whisper)}).start()
        self.addCleanup(patch.stopall)

    def transcribe(self, source_language='auto', *, mode='cpu', **kwargs):
        kwargs.setdefault('checkpoint_path', self.path)
        return providers.transcribe(self.wav, {'asr_device': mode, 'whisper_model': 'small'}, source_language,
                                    self.root, lambda *_: None, **kwargs)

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
        self.assertEqual(self.unloads, ['cpu', 'cpu'])
        self.assertEqual([(item['id'], item['start'], item['end'], item['text']) for item in result],
                         [('1', 1, 2, 'First'), ('2', 119, 121, 'Boundary'), ('3', 123, 124, 'Second')])
        self.assertIn('asr_warning', result[0])
        self.assertEqual(result[0]['asr_metadata']['avg_logprob'], -1.2)
        self.assertEqual(self.transcribe(), result)
        self.assertEqual(len(self.models), 2)  # Complete checkpoints load without a model.

    def test_fresh_chunks_share_one_model_and_complete_checkpoint_is_lazy(self):
        result = self.transcribe()
        self.assertEqual(self.calls, [122, 124, 12])
        self.assertEqual(len(self.models), 1)
        self.assertEqual(self.unloads, ['cpu'])
        self.assertEqual(self.transcribe(), result)
        self.assertEqual(self.calls, [122, 124, 12])

    def test_auto_fallback_resumes_from_committed_cuda_chunks(self):
        whisper = sys.modules['faster_whisper'].WhisperModel
        original_transcribe = whisper.transcribe

        def decode(model, *args, **kwargs):
            rows, info = original_transcribe(model, *args, **kwargs)
            if model.device == 'cuda' and self.calls[-1] == 124:
                def fails():
                    yield next(rows)
                    raise RuntimeError('Library cublas64_12.dll is not found')
                return fails(), info
            return rows, info

        with patch.object(whisper, 'transcribe', decode), patch.object(providers, 'whisper_cuda', return_value=(1, '')):
            result = self.transcribe(mode='auto')
        self.assertEqual(self.calls, [122, 124, 124, 12])
        self.assertEqual(self.unloads, ['cuda', 'cpu'])
        self.assertEqual([row['text'] for row in result], ['First', 'Boundary', 'Second'])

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

    def test_cancellation_mid_generator_preserves_only_committed_windows(self):
        whisper = sys.modules['faster_whisper'].WhisperModel
        original_transcribe = whisper.transcribe
        cancelled = False

        def transcribe(model, *args, **kwargs):
            decoded, info = original_transcribe(model, *args, **kwargs)
            if self.calls[-1] != 124:
                return decoded, info

            def cancel_second_window():
                nonlocal cancelled
                yield next(decoded)
                cancelled = True
                yield next(decoded)
                self.fail('Decoding continued after the cancellation checkpoint')

            return cancel_second_window(), info

        def checkpoint():
            if cancelled:
                raise InterruptedError('cancel mid-generator')

        with patch.object(whisper, 'transcribe', transcribe), self.assertRaises(InterruptedError):
            self.transcribe(checkpoint=checkpoint)
        self.assertEqual(len(json.loads(self.path.read_text(encoding='utf-8'))['chunks']), 1)
        self.assertEqual(list(self.path.parent.glob('.asr-*.part.wav')), [])
        rows = self.transcribe()
        self.assertEqual(self.calls, [122, 124, 124, 12])
        self.assertEqual([(row['start'], row['text']) for row in rows], [(1, 'First'), (119, 'Boundary'), (123, 'Second')])

    def test_cancellation_after_last_chunk_commits_a_complete_checkpoint(self):
        def pause(completed, total):
            if completed == total:
                raise InterruptedError('pause at completion')

        with self.assertRaises(InterruptedError):
            self.transcribe(on_partial=pause)
        self.assertEqual(len(json.loads(self.path.read_text(encoding='utf-8'))['chunks']), 3)
        self.assertEqual([row['text'] for row in self.transcribe()], ['First', 'Boundary', 'Second'])
        self.assertEqual(self.calls, [122, 124, 12])
        self.assertEqual(len(self.models), 1)

    def test_language_unsupported_by_the_local_model_fails_before_decoding(self):
        whisper = sys.modules['faster_whisper'].WhisperModel
        with patch.object(whisper, 'supported_languages', ['en'], create=True):
            for checkpoint_path in (self.path, None):
                with self.subTest(checkpoint_path=checkpoint_path), self.assertRaisesRegex(ValueError, r'Whisper.*th'):
                    self.transcribe('th', checkpoint_path=checkpoint_path)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.path.exists())

    def test_supported_explicit_language_is_forwarded_to_every_window(self):
        whisper = sys.modules['faster_whisper'].WhisperModel
        with patch.object(whisper, 'supported_languages', ['en', 'th'], create=True):
            self.transcribe('th')
        self.assertEqual(self.languages, ['th', 'th', 'th'])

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
