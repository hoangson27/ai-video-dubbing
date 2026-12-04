"""Bounded project preferences and read-only translation context."""
import math
import re


CONSISTENCY_LIMITS = {'character_names': 4000, 'addressing': 1000, 'pronunciations': 4000}
TRANSLATION_PROFILE_FIELDS = ('character_names', 'addressing')
_SENTENCE_END = re.compile(r'''[.!?。！？…]["'”’»\)\]]*$''')


def normalize_consistency_options(options):
    """Omit empty optional fields so old projects keep their option identity."""
    result = {}
    for field, limit in CONSISTENCY_LIMITS.items():
        if field not in options:
            continue
        value = options[field]
        if not isinstance(value, str):
            raise ValueError(f'{field} phải là chuỗi văn bản.')
        value = value.strip()
        if len(value) > limit:
            raise ValueError(f'{field} không được quá {limit:,} ký tự.')
        if value:
            result[field] = value
    return result


def translation_profile(options):
    # Pronunciation changes belong to speech and never alter translation reuse.
    result = {field: value for field, value in normalize_consistency_options(options).items()
              if field in TRANSLATION_PROFILE_FIELDS}
    from .text_profile import normalize_text_profile
    profile = normalize_text_profile(options.get('text_profile'))
    if profile:
        terms = [{'source': term['source'], 'translation': term['translation']}
                 for term in profile['terms'] if term['status'] == 'confirmed' and term['translation']]
        if terms or profile['topic']:
            result['text_profile'] = {'topic': profile['topic'], 'terms': terms}
    return result


def sentence_context(segments, requested_ids):
    """Link adjacent sentence fragments without creating or modifying cue IDs.

    These are quoted excerpts, capped independently of the authoritative source
    lines sent for translation. Scene gaps and completed sentences split groups.
    """
    requested = set(requested_ids)
    groups, current, chars = [], [], 0
    for item in segments:
        excerpt = item['text'][:400]
        previous = current[-1] if current else None
        if previous is not None:
            gap = item['start'] - previous['end']
            if (len(current) >= 6 or chars + len(excerpt) > 1200
                    or not 0 <= item['start'] - previous['start'] or gap > 1
                    or _SENTENCE_END.search(previous['text'].rstrip())):
                groups.append(current)
                current, chars = [], 0
        current.append(item)
        chars += len(excerpt)
    if current:
        groups.append(current)
    result, remaining = [], 2400
    for group in groups:
        if not any(item['id'] in requested for item in group):
            continue
        cues = []
        for item in group:
            if remaining <= 0:
                break
            text = item['text'][:min(400, remaining)]
            cues.append({'id': item['id'], 'text': text})
            remaining -= len(text)
        if cues:
            result.append({'ids': [item['id'] for item in cues], 'cues': cues})
        if len(result) >= 4 or remaining <= 0:
            break
    return result


def duration_hints(segment):
    seconds = max(.01, float(segment['end']) - float(segment['start']))
    return {'target_syllables': max(1, math.floor(seconds * 4.5)),
            'soft_max_syllables': max(1, math.floor(seconds * 5.5))}


def duration_warning(segment, previous_duration=None):
    """An approximate Vietnamese syllable budget is advisory, never a retry gate."""
    seconds = float(segment['end']) - float(segment['start'])
    syllables = len(re.findall(r'[^\W_]+', segment.get('translation') or ''))
    if syllables > duration_hints(segment)['soft_max_syllables'] + 2:
        return f'Bản dịch có khoảng {syllables} âm tiết cho {seconds:.2f} giây; kiểm tra nhịp đọc hoặc rút gọn nếu cần.'
    if previous_duration is not None and abs(seconds - previous_duration) > .01:
        return f'Thời lượng đoạn đổi từ {previous_duration:.2f} sang {seconds:.2f} giây; kiểm tra lại nhịp đọc của bản dịch.'
    return None
