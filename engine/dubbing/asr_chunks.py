"""Resumable Whisper windows with bounded overlap and absolute cue timestamps."""
import math
import tempfile
import unicodedata
import wave
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from . import perf_trace
from .jobs import digest, fingerprint, read_json, safe_tree, write_json

CORE_SECONDS = 120
OVERLAP_SECONDS = 2
MIN_TIMING_OVERLAP = .6
MAX_SPLIT_GAP_SECONDS = .5
BOUNDARY_WARNING = 'Lời nhận dạng ở ranh giới hai khối có thể trùng; nghe lại để kiểm tra.'


@contextmanager
def closing_segments(segments):
    close = getattr(segments, 'close', None)
    failed = True
    try:
        yield segments
        failed = False
    finally:
        if close is not None:
            try:
                close()
            except Exception:
                perf_trace.count('asr.iterator_close_error')
                if not failed:
                    raise


def _boundary_tokens(text):
    # Preserve word boundaries in space-delimited scripts. These scripts may
    # have no spaces at all, so each character can align across a cue split.
    unspaced_scripts = ('CJK', 'HIRAGANA', 'KATAKANA', 'THAI', 'LAO', 'KHMER', 'MYANMAR')
    text = unicodedata.normalize('NFC', text.casefold())
    characters = []
    for index, char in enumerate(text):
        category = unicodedata.category(char)
        if category.startswith('P') and char not in '#@&%‰‱':
            # Punctuation inside a number or before a signed number may be spoken.
            follows_digit = index > 0 and text[index - 1].isdecimal()
            precedes_digit = index + 1 < len(text) and text[index + 1].isdecimal()
            characters.append(char if precedes_digit and (follows_digit or category == 'Pd') else ' ')
        elif unicodedata.name(char, '').startswith(unspaced_scripts):
            characters.extend((' ', char, ' '))
        else:
            characters.append(char)
    return ''.join(characters).split()


def _matching_group(single, tokens, other_rows, other_tokens, first):
    group_start = other_rows[first]['start']
    group_end = group_start
    position = 0
    number = first
    while number in other_rows:
        row = other_rows[number]
        overlap = min(single['end'], row['end']) - max(single['start'], row['start'])
        if (overlap < MIN_TIMING_OVERLAP * (row['end'] - row['start'])
                or abs(row['start'] - group_end) > MAX_SPLIT_GAP_SECONDS):
            break
        part = other_tokens[number]
        if not part or tokens[position:position + len(part)] != part:
            break
        position += len(part)
        group_end = row['end']
        if position == len(tokens):
            intersection = min(single['end'], group_end) - max(single['start'], group_start)
            union = max(single['end'], group_end) - min(single['start'], group_start)
            if intersection >= MIN_TIMING_OVERLAP * union:
                return tuple(range(first, number + 1))
            break
        number += 1
    return ()


def _note_boundary_alternative(row, chunk, other):
    metadata = dict(row.get('asr_metadata') or {})
    alternative = dict(chunk=chunk, start=other['start'], end=other['end'], text=other['text'])
    metadata['boundary_alternatives'] = [*metadata.get('boundary_alternatives', ()), alternative]
    row['asr_metadata'] = metadata
    warning = row.get('asr_warning') or ''
    if BOUNDARY_WARNING not in warning:
        row['asr_warning'] = f'{warning} {BOUNDARY_WARNING}'.strip()


def _reconcile_boundary(left_rows, right_rows, index):
    boundary = index * CORE_SECONDS

    def in_overlap(rows):
        return {number: row for number, row in enumerate(rows)
                if row['end'] > boundary - OVERLAP_SECONDS and row['start'] < boundary + OVERLAP_SECONDS}

    left, right = in_overlap(left_rows), in_overlap(right_rows)
    left_tokens = {number: _boundary_tokens(row['text']) for number, row in left.items()}
    right_tokens = {number: _boundary_tokens(row['text']) for number, row in right.items()}
    overlaps = []
    candidates = set()
    for a, earlier in left.items():
        for b, later in right.items():
            if earlier['end'] <= later['start'] or later['end'] <= earlier['start']:
                continue
            overlaps.append((a, b))
            group = _matching_group(earlier, left_tokens[a], right, right_tokens, b)
            if group:
                candidates.add(((a,), group))
            group = _matching_group(later, right_tokens[b], left, left_tokens, a)
            if group:
                candidates.add((group, (b,)))

    # A row with competing matches could be a genuine repetition.
    left_matches = Counter(a for group, _ in candidates for a in group)
    right_matches = Counter(b for _, group in candidates for b in group)
    dropped_left, dropped_right, confirmed = set(), set(), set()
    for earlier, later in candidates:
        if any(left_matches[a] != 1 for a in earlier) or any(right_matches[b] != 1 for b in later):
            continue
        confirmed.update((a, b) for a in earlier for b in later)
        if len(later) > len(earlier):
            dropped_left.update(earlier)
        elif len(earlier) > len(later):
            dropped_right.update(later)
        else:
            a, b = earlier[0], later[0]
            left_midpoint = (left[a]['start'] + left[a]['end']) / 2
            right_midpoint = (right[b]['start'] + right[b]['end']) / 2
            if left_midpoint >= boundary and right_midpoint >= boundary:
                dropped_left.add(a)
            else:
                dropped_right.add(b)

    for a, b in overlaps:
        if (a, b) not in confirmed:
            _note_boundary_alternative(left[a], index + 1, right[b])
            _note_boundary_alternative(right[b], index, left[a])
    return dropped_left, dropped_right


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
        windows = [[dict(row) for row in chunk] for chunk in self.chunks]
        dropped = [set() for _ in windows]
        for index in range(1, len(windows)):
            left, right = _reconcile_boundary(windows[index - 1], windows[index], index)
            dropped[index - 1].update(left)
            dropped[index].update(right)
        rows = sorted((row for window, exclusions in zip(windows, dropped)
                       for number, row in enumerate(window) if number not in exclusions),
                      key=lambda row: (row['start'], row['end']))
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
                with perf_trace.span("asr.temp_audio_io"):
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
                with perf_trace.span("asr.prepare_and_decode"):
                    decoded, info = model.transcribe(str(temporary), language=language, vad_filter=True)
                rows = []
                with closing_segments(decoded):
                    emit('info', f'Nhận dạng khối {index + 1}/{self.total} · {info.language} ({info.language_probability:.0%}).')
                    with perf_trace.span("asr.inference_and_segments"):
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
