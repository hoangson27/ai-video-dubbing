"""Local perceived voice classification for TTS routing, not speaker identity.

Setup explicitly downloads pinned weights. Inference never accesses the network.
The author's English evaluation does not establish accuracy for every language;
short, silent and uncertain regions are labelled unknown for manual review.
"""

import hashlib
import json
import math
import os
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .jobs import safe_tree, write_json

MODEL_REPO = 'prithivMLmods/Common-Voice-Gender-Detection-ONNX'
MODEL_REVISION = '8d7fc28d26889a8763098f9e49fed002b15d2d3f'
MODEL_ASSET = 'onnx/model_int8.onnx'
MODEL_SHA256 = '8ef0097a3d52219a71de74a52d35bdf4eafa96e560e5735b2c4cb31113c480b5'
MODEL_BYTES = 95_387_461
CLASSIFIER_ID = f'voice-gender-v1:{MODEL_REVISION}:{MODEL_SHA256}'
MODEL_URL = f'https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{MODEL_ASSET}'
MIN_SECONDS = .6
MAX_SECONDS = 6
MIN_RMS = .003
MIN_CONFIDENCE = .75


def _directory(data_dir):
    root = Path(data_dir)
    if not root.is_absolute():
        raise ValueError('Voice classifier data directory must be absolute.')
    safe_tree(root)
    root = root.resolve()
    directory = root / 'models' / 'voice-gender'
    safe_tree(directory)
    if not directory.resolve().is_relative_to(root):
        raise ValueError('Voice classifier model must remain inside the application data directory.')
    return directory


def _receipt():
    return {'schema': 1, 'classifier': CLASSIFIER_ID, 'repo': MODEL_REPO, 'revision': MODEL_REVISION,
            'asset': MODEL_ASSET, 'sha256': MODEL_SHA256, 'bytes': MODEL_BYTES, 'license': 'Apache-2.0'}


@lru_cache(maxsize=16)
def _checksum(path, identity):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _validate_file(path):
    safe_tree(path)
    stat = path.stat()
    if not path.is_file() or stat.st_size != MODEL_BYTES:
        raise ValueError('Voice classifier model has an invalid size. Run Setup to repair it.')
    identity = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
    if _checksum(str(path), identity) != MODEL_SHA256:
        raise ValueError('Voice classifier model SHA256 does not match the pinned weights. Run Setup.')


def model_status(data_dir):
    """Read-only local validation; imports neither ONNX nor audio libraries."""
    path = None
    try:
        directory = _directory(data_dir)
        path = directory / 'model.onnx'
        receipt_path = directory / 'receipt.json'
        safe_tree(receipt_path)
        if not receipt_path.is_file() or receipt_path.stat().st_size > 16384:
            raise FileNotFoundError('Thiếu model phân loại giọng nam/nữ. Chạy Thiết lập tự động.')
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        if not isinstance(receipt, dict) or receipt != _receipt():
            raise ValueError('Voice classifier receipt does not match the pinned model. Run Setup.')
        _validate_file(path)
        return {'ready': True, 'status': 'installed', 'path': str(path), 'detail': f'ONNX/CPU · {path}'}
    except FileNotFoundError as error:
        return {'ready': False, 'status': 'missing', 'path': str(path) if path else '', 'detail': str(error)}
    except (OSError, ValueError, TypeError) as error:
        return {'ready': False, 'status': 'incompatible', 'path': str(path) if path else '', 'detail': str(error)}


def _download(url, destination):
    request = Request(url, headers={'User-Agent': 'AI-Video-Dubbing/voice-gender-1'})
    with urlopen(request, timeout=60) as response:
        if urlparse(response.geturl()).scheme != 'https':
            raise ValueError('Voice classifier downloads require HTTPS.')
        size = response.headers.get('Content-Length')
        if size is not None and int(size) != MODEL_BYTES:
            raise ValueError('Voice classifier download has an unexpected size.')
        total = 0
        with destination.open('xb') as output:
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > MODEL_BYTES:
                    raise ValueError('Voice classifier download exceeds the pinned size.')
                output.write(block)
        if total != MODEL_BYTES:
            raise ValueError('Voice classifier download is incomplete.')


def ensure_model(data_dir, download=None):
    """Explicit setup only. Validate staging before replacing; keep old weights."""
    directory = _directory(data_dir)
    current = model_status(data_dir)
    if current['ready']:
        return Path(current['path'])
    directory.parent.mkdir(parents=True, exist_ok=True)
    stage = directory.with_name('.voice-gender-download-' + uuid.uuid4().hex)
    safe_tree(stage)
    stage.mkdir()
    model = stage / 'model.onnx'
    (download or _download)(MODEL_URL, model)
    _validate_file(model)
    write_json(stage / 'receipt.json', _receipt())
    (stage / 'NOTICE.txt').write_text(
        f'Voice classifier: {MODEL_REPO}\nRevision: {MODEL_REVISION}\nLicense: Apache-2.0\n'
        f'Model card: https://huggingface.co/{MODEL_REPO}\n'
        'Labels describe estimated voice characteristics for TTS routing, not gender identity.\n',
        encoding='utf-8',
    )
    backup = directory.with_name('voice-gender.backup-' + uuid.uuid4().hex) if directory.exists() else None
    safe_tree(directory)
    if backup:
        directory.rename(backup)
    try:
        stage.rename(directory)
    except OSError:
        if backup and not directory.exists():
            backup.rename(directory)
        raise
    return directory / 'model.onnx'


class VoiceGenderClassifier:
    def __init__(self, data_dir):
        status = model_status(data_dir)
        if not status['ready']:
            raise FileNotFoundError(status['detail'])
        self.model = status['path']
        self.session = None

    def _session(self):
        if self.session is None:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = min(4, os.cpu_count() or 1)
            options.inter_op_num_threads = 1
            self.session = ort.InferenceSession(self.model, sess_options=options, providers=['CPUExecutionProvider'])
            inputs = self.session.get_inputs()
            if len(inputs) != 1 or inputs[0].name != 'input_values' or inputs[0].type != 'tensor(float)':
                self.session = None
                raise RuntimeError('Voice classifier ONNX graph has incompatible inputs.')
        return self.session

    def classify(self, audio, start, end):
        """Classify one bounded single-speaker region; return unknown when unsure."""
        if (not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start):
            raise ValueError('Voice classifier needs a finite, positive audio region.')
        unknown = {'gender': 'unknown', 'confidence': 0.0}
        if end - start < MIN_SECONDS:
            return unknown
        import numpy as np
        import soundfile as sf

        with sf.SoundFile(str(audio)) as source:
            rate = source.samplerate
            if not 8000 <= rate <= 192000 or not 1 <= source.channels <= 2:
                raise ValueError('Voice classifier requires mono/stereo audio with a supported sample rate.')
            last = min(end, len(source) / rate)
            if last - start < MIN_SECONDS:
                return unknown
            duration = min(last - start, MAX_SECONDS)
            offset = start + max(0, (last - start - duration) / 2)
            source.seek(min(len(source), round(offset * rate)))
            waveform = source.read(round(duration * rate), dtype='float32', always_2d=True).mean(axis=1)
        if waveform.size < round(MIN_SECONDS * rate) or not np.isfinite(waveform).all():
            return unknown
        centered = waveform - waveform.mean()
        if float(np.sqrt(np.mean(centered * centered))) < MIN_RMS:
            return unknown
        if rate != 16000:
            count = round(waveform.size * 16000 / rate)
            waveform = np.interp(np.arange(count) * rate / 16000, np.arange(waveform.size), waveform).astype(np.float32)
        # Wav2Vec2FeatureExtractor: zero mean/unit variance with epsilon1e-7.
        waveform = (waveform - waveform.mean()) / np.sqrt(waveform.var() + 1e-7)
        values = np.ascontiguousarray(waveform[None, :], dtype=np.float32)
        logits = np.asarray(self._session().run(None, {'input_values': values})[0])
        if logits.shape != (1, 2) or not np.isfinite(logits).all():
            raise RuntimeError('Voice classifier returned incompatible logits.')
        scores = np.exp(logits[0].astype(np.float64) - float(logits[0].max()))
        scores /= scores.sum()
        index = int(scores.argmax())
        confidence = float(scores[index])
        gender = ('female', 'male')[index] if confidence >= MIN_CONFIDENCE else 'unknown'
        return {'gender': gender, 'confidence': confidence}
