"""Resumable Whisper windows with bounded overlap and absolute cue timestamps."""
import math
import tempfile
import wave
from pathlib import Path

from .jobs import digest, fingerprint, read_json, safe_tree, write_json

CORE_SECONDS = 120
OVERLAP_SECONDS = 2


class ASRChunks:
    def __init__(self, wav, weights, model_files, identity, path, checkpoint=None, on_partial=None):
        self.wav, self.path = Path(wav), Path(path)
        safe_tree(self.path)
        self.checkpoint = checkpoint or (lambda: None)
        self.on_partial = on_partial or (lambda *_: None)
        with wave.open(str(wav), 'rb') as audio:
            self.params = audio.getparams()
        self.duration = self.params.nframes / self.params.framerate
        self.total = max(1, math.ceil(self.duration / CORE_SECONDS))
        self.key = digest('asr-chunks-v2', fingerprint(self.wav),
                          [fingerprint(weights / name) for name in model_files if (weights / name).is_file()], identity)
        self.chunks = []
        if self.path.is_file():
            saved = read_json(self.path)
            if saved.get('key') == self.key:
                chunks = saved.get('chunks')
                if (saved.get('version') != 1 or not isinstance(chunks, list) or len(chunks) > self.total
                        or any(not isinstance(chunk, list) for chunk in chunks)):
                    raise ValueError('Checkpoint nhận dạng không hợp lệ.')
                for chunk in chunks:
                    for row in chunk:
                        if (not isinstance(row, dict) or not isinstance(row.get('text'), str)
                                or not isinstance(row.get('start'), (int, float))
                                or not isinstance(row.get('end'), (int, float))
                                or not 0 <= row['start'] < row['end'] <= self.duration):
                            raise ValueError('Đoạn checkpoint nhận dạng không hợp lệ.')
                self.chunks = chunks

    @property
    def complete(self):
        return len(self.chunks) == self.total

    def result(self):
        entries = []
        def owns(index, row):
            return index * CORE_SECONDS <= (row['start'] + row['end']) / 2 < min(self.duration, (index + 1) * CORE_SECONDS)
        for index, chunk in enumerate(self.chunks):
            boundary = index * CORE_SECONDS
            previous = [entry for entry in entries if entry[0] == index - 1 and entry[1]['end'] >= boundary - OVERLAP_SECONDS]
            matched = set()
            for source in chunk:
                row = dict(source)
                overlaps = [(number, entry) for number, entry in enumerate(previous) if number not in matched
                            and entry[1]['end'] > row['start'] and row['end'] > entry[1]['start']]
                same = next(((number, entry) for number, entry in overlaps
                             if ' '.join(entry[1]['text'].casefold().split()) == ' '.join(row['text'].casefold().split())), None)
                if same is not None:
                    number, entry = same
                    matched.add(number)
                    if owns(index, row) and not owns(entry[0], entry[1]):
                        entry[:] = [index, row]
                    continue
                if overlaps:
                    # Different overlap hypotheses remain inspectable instead
                    # of silently removing words at a window boundary.
                    row['asr_warning'] = 'Lời nhận dạng ở ranh giới hai khối có thể trùng; nghe lại để kiểm tra.'
                    for _, entry in overlaps:
                        entry[1]['asr_warning'] = row['asr_warning']
                entries.append([index, row])
        rows = sorted((row for _, row in entries), key=lambda row: (row['start'], row['end']))
        return [dict(row, id=str(index + 1)) for index, row in enumerate(rows)]

    def run(self, model, language, emit):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for index in range(len(self.chunks), self.total):
            self.checkpoint()
            core_start = index * CORE_SECONDS
            core_end = min(self.duration, core_start + CORE_SECONDS)
            window_start = max(0, core_start - OVERLAP_SECONDS)
            window_end = min(self.duration, core_end + OVERLAP_SECONDS)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix='.asr-', suffix='.part.wav', delete=False) as file:
                    temporary = Path(file.name)
                with wave.open(str(self.wav), 'rb') as source, wave.open(str(temporary), 'wb') as target:
                    target.setparams(self.params)
                    first = round(window_start * self.params.framerate)
                    source.setpos(first)
                    remaining = round(window_end * self.params.framerate) - first
                    while remaining:
                        self.checkpoint()
                        count = min(remaining, 65_536)
                        data = source.readframes(count)
                        if len(data) != count * self.params.nchannels * self.params.sampwidth:
                            raise ValueError('Âm thanh nguồn bị thiếu dữ liệu.')
                        target.writeframesraw(data)
                        remaining -= count
                decoded, info = model.transcribe(str(temporary), language=language, vad_filter=True)
                emit('info', f'Nhận dạng khối {index + 1}/{self.total} · {info.language} ({info.language_probability:.0%}).')
                rows = []
                for cue in decoded:
                    self.checkpoint()
                    start, end = window_start + cue.start, min(self.duration, window_start + cue.end)
                    text = cue.text.strip()
                    if (not text or not math.isfinite(start) or not math.isfinite(end)
                            or not 0 <= start < end):
                        continue
                    metadata = {'language': info.language}
                    for key in ('avg_logprob', 'no_speech_prob', 'compression_ratio'):
                        value = getattr(cue, key, None)
                        if isinstance(value, (float, int)) and math.isfinite(value):
                            metadata[key] = value
                    probability = getattr(info, 'language_probability', None)
                    if isinstance(probability, (float, int)) and math.isfinite(probability):
                        metadata['language_probability'] = probability
                    uncertain = (metadata.get('avg_logprob', 0) < -1 or metadata.get('no_speech_prob', 0) > .6
                                 or metadata.get('compression_ratio', 0) > 2.4 or metadata.get('language_probability', 1) < .5)
                    rows.append({'start': start, 'end': end, 'text': text, 'asr_metadata': metadata,
                                 'asr_warning': 'Nhận dạng chưa chắc chắn; nghe lại lời gốc để kiểm tra.' if uncertain else None})
                self.checkpoint()
                candidate = self.chunks + [rows]
                write_json(self.path, {'version': 1, 'key': self.key, 'chunks': candidate})
                self.chunks = candidate
                self.on_partial(len(self.chunks), self.total)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        return self.result()
