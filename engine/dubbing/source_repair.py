"""Bounded, evidence-based source warning repair with stable cue IDs.

This adapter stores completed model evidence for resuming after cancellation
and uses verified word timestamps.
"""
import math
import uuid
import wave
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from . import perf_trace, providers
from .asr_chunks import _boundary_tokens
from .jobs import digest, fingerprint, read_json, safe_tree, write_json
from .project_edits import STALE_REPAIR, protected_source

VERSION = 'source-repair-v2'
_CODES = frozenset(('source_asr', 'source_boundary', 'source_overlap', 'timing_no_slot'))
_PADDING = .30
_MAX_WINDOW = 20.
SOURCE_REVIEW = 'Cửa sổ có đoạn nguồn, bản dịch hoặc bản thu được giữ nguyên. Hãy rà soát cả nhóm.'


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _groups(rows):
    """Connected overlap components; include contained and tied source cues."""
    current, end = [], -math.inf
    for row in sorted(rows, key=lambda row: (row['start'], row['end'])):
        if current and row['start'] >= end:
            yield current
            current = []
        current.append(row)
        end = max(end if len(current) > 1 else -math.inf, row['end'])
    if current:
        yield current


def _owned_source(engine, job):
    directory = engine.jobs.directory(job['id']).resolve()
    value = job.get('artifacts', {}).get('source_audio')
    if value:
        source = Path(value)
        safe_tree(source)
        if not source.resolve().is_relative_to(directory):
            raise ValueError('Âm thanh nguồn không thuộc thư mục dự án.')
    if not value or not Path(value).is_file():
        engine.stage_extract(job)
        job['stages']['extract'].update(status='ready', key=engine.stage_key(job, 'extract'))
        engine.save_event(job)
        engine.boundary()
    source = Path(job['artifacts']['source_audio'])
    safe_tree(source)
    if not source.resolve().is_relative_to(directory):
        raise ValueError('Âm thanh nguồn không thuộc thư mục dự án.')
    with wave.open(str(source), 'rb') as audio:
        params = audio.getparams()
        if (params.nchannels, params.sampwidth, params.comptype) != (1, 2, 'NONE') or params.framerate <= 0:
            raise ValueError('Âm thanh nguồn phải là WAV PCM mono 16-bit.')
        duration = params.nframes / params.framerate
    video_duration = (job.get('metadata') or {}).get('duration')
    if _number(video_duration) and video_duration > 0:
        duration = min(duration, video_duration)
    return source, params, duration


@perf_trace.timed("asr.temp_audio_io")
def _crop(source, params, start, end, destination, checkpoint):
    with wave.open(str(source), 'rb') as source_audio, wave.open(str(destination), 'wb') as output:
        output.setparams(params)
        first = round(start * params.framerate)
        source_audio.setpos(first)
        remaining = round(end * params.framerate) - first
        while remaining:
            checkpoint()
            count = min(remaining, 65_536)
            data = source_audio.readframes(count)
            if len(data) != count * params.nchannels * params.sampwidth:
                raise ValueError('Âm thanh nguồn bị thiếu dữ liệu.')
            output.writeframesraw(data)
            remaining -= count


def _validated_metadata(row):
    metadata = row.get('asr_metadata') or {}
    if (any(not _number(metadata.get(key)) for key in
            ('avg_logprob', 'no_speech_prob', 'compression_ratio', 'language_probability'))
            or metadata['avg_logprob'] < -.65 or not 0 <= metadata['no_speech_prob'] <= .35
            or not 0 < metadata['compression_ratio'] <= 2.0
            or not .75 <= metadata['language_probability'] <= 1):
        raise ValueError('Nhận dạng lại vẫn chưa đủ chắc chắn để tự sửa lời nguồn.')
    return metadata


def _validated_words(recognized, length):
    if not isinstance(recognized, list) or not recognized:
        raise ValueError('Không nhận dạng được lời nguồn đủ chắc chắn.')
    words, probabilities = [], []
    for row in recognized:
        if not isinstance(row, dict):
            raise ValueError('Kết quả nhận dạng chi tiết không hợp lệ.')
        metadata = _validated_metadata(row)
        row_words = row.get('words')
        if not isinstance(row_words, list) or not row_words:
            raise ValueError('Thiếu mốc từng từ để kiểm chứng lời nguồn.')
        tokens = []
        for word in row_words:
            if (not isinstance(word, dict) or not isinstance(word.get('word'), str)
                    or any(not _number(word.get(key)) for key in ('start', 'end', 'probability'))
                    or not 0 <= word['start'] < word['end'] <= length
                    or not .5 <= word['probability'] <= 1
                    or (words and word['start'] < words[-1]['end'])):
                raise ValueError('Mốc từng từ hoặc độ chắc chắn chưa đủ để tự căn nguồn.')
            part = _boundary_tokens(word['word'])
            if not part:
                continue
            words.append(dict(word, tokens=part, metadata=metadata))
            probabilities.append(word['probability'])
            tokens.extend(part)
        if tokens != _boundary_tokens(row.get('text', '')):
            raise ValueError('Mốc từng từ chưa bao phủ đầy đủ lời nguồn nhận dạng lại.')
    if not words or sum(probabilities) / len(probabilities) < .8:
        raise ValueError('Nhận dạng lại vẫn chưa đủ chắc chắn để tự sửa lời nguồn.')
    return words


def _mapping(members, recognized, words, offset, lower, upper):
    if len(members) == 1:
        text = ' '.join(row['text'].strip() for row in recognized)
        plans = [(members[0], text, words[0], words[-1])]
    else:
        expected = [_boundary_tokens(row['text']) for row in members]
        flat = [token for word in words for token in word['tokens']]
        if any(not tokens for tokens in expected) or [token for tokens in expected for token in tokens] != flat:
            raise ValueError('Không ánh xạ chắc chắn từng từ vào các đoạn chồng mốc; giữ đủ mọi ID để rà soát.')
        positions, cursor = {}, 0
        for index, word in enumerate(words):
            positions[cursor] = index
            cursor += len(word['tokens'])
        positions[cursor] = len(words)
        plans, cursor = [], 0
        for row, tokens in zip(members, expected):
            end = cursor + len(tokens)
            if cursor not in positions or end not in positions:
                raise ValueError('Mốc một từ đi qua biên hai đoạn; không chia thời gian theo số chữ.')
            plans.append((row, row['text'], words[positions[cursor]], words[positions[end] - 1]))
            cursor = end
    result, previous_end = [], lower
    for row, text, first, last in plans:
        start, end = offset + first['start'], offset + last['end']
        if not text.strip() or not previous_end <= start < end <= upper:
            raise ValueError('Mốc nguồn mới vẫn chồng đoạn khác hoặc vượt video; chưa thể tự sửa.')
        result.append({'segment_id': row['id'], 'text': text.strip(), 'start': start, 'end': end,
                       'asr_metadata': dict(first['metadata'])})
        previous_end = end
    return result


def _resegment_boundary(members, recognized, start, lower, upper):
    """Use independent whole-window recognition for overlapping Whisper chunk alternatives."""
    protected = ('manual_takes', 'speech_override', 'speech_edit_history', 'edits')
    cues = {(row['start'], row['end'], row['text']) for row in members}
    if (not isinstance(recognized, list) or not 0 < len(recognized) <= len(members) or len(members) < 2
            or any(protected_source(row) or any(row.get(key) for key in protected)
                   or row.get('voice_gender_override', 'auto') != 'auto'
                   for row in members)):
        return []
    linked = [{(alt.get('start'), alt.get('end'), alt.get('text'))
               for alt in (row.get('asr_metadata') or {}).get('boundary_alternatives', [])
               if isinstance(alt, dict) and _number(alt.get('start')) and _number(alt.get('end'))
               and isinstance(alt.get('text'), str)} for row in members]
    if any(not alternatives.intersection(cues - {(row['start'], row['end'], row['text'])})
           for row, alternatives in zip(members, linked)):
        return []
    source_tokens = [_boundary_tokens(row['text']) for row in members]
    proposed, previous_end = [], lower
    for row in recognized:
        if (not isinstance(row, dict) or not isinstance(row.get('text'), str)
                or not all(_number(row.get(field)) for field in ('start', 'end'))):
            return []
        metadata = _validated_metadata(row)
        begins, ends = start + row['start'], start + row['end']
        if not previous_end <= begins < ends <= upper or not _boundary_tokens(row['text']):
            return []
        proposed.append(dict(text=row['text'].strip(), start=begins, end=ends, asr_metadata=dict(metadata)))
        previous_end = ends
    if (abs(proposed[0]['start'] - members[0]['start']) > .6
            or abs(proposed[-1]['end'] - max(row['end'] for row in members)) > .6):
        return []
    new_tokens = [_boundary_tokens(row['text']) for row in proposed]
    joined = [token for tokens in new_tokens for token in tokens]
    covered, old_matches = set(), 0
    for tokens in source_tokens:
        for match in SequenceMatcher(None, tokens, joined, autojunk=False).get_matching_blocks():
            old_matches += match.size
            covered.update(range(match.b, match.b + match.size))
    if (old_matches < .80 * sum(map(len, source_tokens)) or len(covered) < .80 * len(joined)):
        return []
    # Preserve the IDs best supported by both time and text, in source order.
    def score(indices):
        return sum(
            SequenceMatcher(None, source_tokens[i], tokens, autojunk=False).ratio()
            + max(0., min(old['end'], new['end']) - max(old['start'], new['start']))
            / (max(old['end'], new['end']) - min(old['start'], new['start']))
            for i, old, new, tokens in zip(indices, (members[i] for i in indices), proposed, new_tokens))
    keep = max(combinations(range(len(members)), len(proposed)), key=score)
    for index, row in zip(keep, proposed):
        row['id'] = members[index]['id']
    return proposed


def _commit_boundary(engine, job, identities, replacement):
    from .stages import invalidate, write_segments
    translation = engine.effective_translation_identity(job, resolve_model=False)
    keep_translation = job.get('translation_key') == engine.translation_signature(job, translation)
    rows = sorted([row for row in job['segments'] if row['id'] not in identities] + replacement,
                  key=lambda row: (row['start'], row['end']))
    directory = engine.jobs.directory(job['id']) / '03-transcript'
    path = directory / f'transcript-{uuid.uuid4().hex[:12]}.json'
    record = job['stages']['transcribe']
    write_segments(path, rows, record['key'])
    job.update(segments=rows, text_profile_proposal=None, translation_repair=None)
    job['artifacts']['transcript'] = str(path)
    record.update(completed=len(rows), total=len(rows))
    invalidate(job, 'translate')
    if keep_translation:
        job['translation_key'] = engine.translation_signature(job, translation)
    engine.save_event(job)
    engine.boundary()


@perf_trace.timed("asr.source_repair")
def repair_source_warnings(engine, job, issues, *, attempt=None):
    """Attempt supported source issues once per current window identity.

    Returns one outcome per requested issue. Completed evidence is reused on
    cancellation/resume. The orchestrator revalidates translations and audio.
    """
    from .pipeline import Cancelled, Paused
    outcomes = [dict(segment_id=issue.get('segment_id'), code=issue.get('code'), status='unresolved',
                     reason='Loại cảnh báo không thuộc bước kiểm tra lại lời nguồn.') for issue in issues]
    requested = {issue.get('segment_id') for issue in issues if issue.get('code') in _CODES}
    if not requested:
        return outcomes
    rows = job.get('segments', [])
    if any(not isinstance(row.get('text'), str) or any(not _number(row.get(key)) for key in ('start', 'end')) for row in rows):
        for result in outcomes:
            result['reason'] = 'Dữ liệu mốc/lời nguồn không hợp lệ để tạo cửa sổ nhận dạng.'
        return outcomes
    source_info = None
    revision = job.get('revision', 0)
    for members in _groups(rows):
        identities = {row['id'] for row in members}
        selected = [index for index, issue in enumerate(issues)
                    if issue.get('segment_id') in identities and issue.get('code') in _CODES]
        if not selected:
            continue
        try:
            engine.checkpoint()
            if job.get('revision', 0) != revision:
                raise ValueError(STALE_REPAIR)
            if any(protected_source(row) for row in members):
                raise ValueError(SOURCE_REVIEW)
            if attempt is not None:
                for index in selected:
                    outcomes[index]['reason'] = ''
                selected = [index for index in selected if attempt(issues[index])]
                if not selected:
                    continue
            if source_info is None:
                source_info = _owned_source(engine, job)
            source, params, duration = source_info
            ordered = sorted(job['segments'], key=lambda row: (row['start'], row['end']))
            positions = {row['id']: index for index, row in enumerate(ordered)}
            if any(ordered[positions[row['id']]] is not row for row in members):
                raise ValueError(STALE_REPAIR)
            first, last = positions[members[0]['id']], positions[members[-1]['id']]
            lower = max(0., ordered[first - 1]['end'] if first else 0.)
            upper = min(duration, ordered[last + 1]['start'] if last + 1 < len(ordered) else duration)
            start = max(lower, min(row['start'] for row in members) - _PADDING)
            end = min(upper, max(max(row['start'], row['end']) for row in members) + _PADDING)
            if end <= start or end - start > _MAX_WINDOW or len(members) > 6:
                raise ValueError('Cửa sổ nguồn không hợp lệ hoặc quá lớn để tự sửa an toàn (tối đa 6 đoạn/20 giây).')
            before = [{key: row.get(key) for key in ('id', 'text', 'start', 'end', 'asr_metadata', 'asr_warning', 'source_boundary_warning')}
                      for row in members]
            identity = {'source': fingerprint(source), 'settings': {key: engine.settings.get(key) for key in
                        ('whisper_model', 'asr_device', 'hardware_mode')}, 'language': job['options'].get('source_language', 'auto')}
            model_path = providers.whisper_model_path(engine.settings, engine.data_dir) / 'model.bin'
            if model_path.is_file():
                identity['model'] = fingerprint(model_path)

            def current_inputs():
                return digest(job['id'], job['options'], job.get('settings'), job.get('metadata'),
                              job.get('artifacts', {}).get('source_audio'), fingerprint(source),
                              fingerprint(model_path) if model_path.is_file() else None,
                              [(row['id'], row['start'], row['end']) for row in job['segments']])

            input_key = current_inputs()
            member_keys = {row['id']: digest(row) for row in members}

            def validate_members():
                if job.get('revision', 0) != revision or current_inputs() != input_key:
                    raise ValueError(STALE_REPAIR)
                for row in members:
                    current = engine.find_segment(job, row['id'])
                    if current is not row or digest(current) != member_keys[row['id']]:
                        raise ValueError(STALE_REPAIR)
                    if protected_source(current):
                        raise ValueError(SOURCE_REVIEW)

            key = digest(VERSION, identity, before, start, end)
            directory = engine.jobs.directory(job['id']) / '03-transcript'
            receipt = directory / f'source-repair-{key[:24]}.json'
            try:
                saved = read_json(receipt)
            except (OSError, ValueError):
                saved = {}
            recognized = saved.get('recognized') if saved.get('version') == VERSION and saved.get('key') == key else None
            if recognized is None:
                perf_trace.count('asr.repair_receipt_miss')
                directory.mkdir(parents=True, exist_ok=True)
                temporary = directory / f'.source-repair-{uuid.uuid4().hex[:12]}.part.wav'
                try:
                    _crop(source, params, start, end, temporary, engine.checkpoint)
                    recognized = providers.transcribe(temporary, engine.settings, identity['language'], engine.data_dir,
                                                       engine.log, checkpoint=engine.checkpoint, detailed=True,
                                                       session=engine.whisper_for_inference())
                    # Persist the complete response before cancellation-sensitive checkpoint/logging.
                    write_json(receipt, {'version': VERSION, 'key': key, 'window': [start, end], 'identity': identity,
                                         'recognized': recognized})
                finally:
                    temporary.unlink(missing_ok=True)
            else:
                perf_trace.count('asr.repair_receipt_hit')
            engine.checkpoint()
            validate_members()
            resegmented = False
            try:
                words = _validated_words(recognized, end - start)
                if ((start > 0 and words[0]['start'] < .02)
                        or (end < duration and end - start - words[-1]['end'] < .02)):
                    raise ValueError('Lời nhận dạng chạm biên cửa sổ cắt; chưa chứng minh giữ đủ nội dung nguồn.')
                plans = _mapping(members, recognized, words, start, lower, upper)
            except ValueError:
                replacement = _resegment_boundary(members, recognized, start, lower, upper)
                if not replacement:
                    raise
                for row in replacement:
                    row['asr_metadata']['source_repair'] = {
                        'version': VERSION, 'key': key, 'receipt': f'03-transcript/{receipt.name}',
                    }
                _commit_boundary(engine, job, identities, replacement)
                revision += 1
                plans = []
                resegmented = True
            for plan in plans:
                validate_members()
                row = next(row for row in members if row['id'] == plan['segment_id'])
                engine.edit_source(job, plan, automatic=True)
                revision = job.get('revision', 0)
                row['asr_metadata'] = dict(plan['asr_metadata'], source_repair={
                    'version': VERSION, 'key': key, 'receipt': f'03-transcript/{receipt.name}'})
                row.pop('asr_warning', None)
                row.pop('source_boundary_warning', None)
                input_key = current_inputs()
                member_keys = {member['id']: digest(member) for member in members}
                engine.save_event(job)
                engine.boundary()
            for index in selected:
                reason = ('Đã chia lại cụm nhận dạng trùng bằng mốc câu từ cửa sổ âm thanh liên tục.' if resegmented
                          else 'Đã kiểm tra lại bằng âm thanh nguồn, độ chắc chắn và mốc từng từ.')
                outcomes[index].update(status='fixed', reason=reason)
        except (Cancelled, Paused):
            raise
        except (OSError, ValueError, RuntimeError, ImportError, wave.Error, EOFError, KeyError, TypeError) as error:
            for index in selected:
                outcomes[index]['reason'] = str(error)
    return outcomes
