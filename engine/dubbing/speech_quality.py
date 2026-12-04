"""Authoritative local checks for a cue's Vietnamese speech input."""
import math
import re
from functools import lru_cache

from . import providers
from .consistency import duration_warning
from .jobs import digest
from .spoken import SPOKEN_TEXT_VERSION, clean_spoken_text, is_foreign_letter, prepare_spoken_text, spoken_input
from .text_profile import term_in_source

VERSION = 'speech-quality-v3'
_WORD = re.compile(r'[^\W\d_]+')
_NUMBER = re.compile(r'\d+(?:[,.]\d+)*')
_MATH_LETTER = re.compile(r'(?<!\w)[Α-Ωα-ω](?=\s*[=+*/≤≥])|(?<=[=+*/≤≥])\s*[Α-Ωα-ω](?!\w)')


def _issue(code, message):
    return {'code': code, 'message': message}


def _message(value):
    return value.strip(' \t\r\n\v\f\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff') if isinstance(value, str) else ''


def _named_phrase(words):
    return (1 <= len(words) <= 5 and (len(words) <= 2 or not all(word.isupper() for word in words))
            and words[0][0].isupper() and words[-1][0].isupper()
            and all(word[0].isupper() or len(word) <= 3 for word in words[1:-1]))


@lru_cache(maxsize=4096)
def _language_evidence(text, source_language='auto'):
    from .language_quality import discovery_scores, language_evidence
    discovered = discovery_scores(text, providers._translation_language_detector())
    return language_evidence(text, source_language, discovered)


def _language_checks(source, spoken, language, blockers, warnings):
    formula_free = _MATH_LETTER.sub(' ', spoken)
    foreign = list(dict.fromkeys(character for character in formula_free if is_foreign_letter(character)))
    if foreign:
        examples = ''.join(foreign[:12])
        blockers.append(_issue('foreign_script', f'Lời đọc còn chữ ngoài hệ Latin chưa có cách đọc: {examples}.'))
        return

    sample = formula_free[:2000]
    words = _WORD.findall(sample)
    if not words or len(words) < 2:
        return
    source_words = _WORD.findall(_MATH_LETTER.sub(' ', clean_spoken_text(source))[:2000].casefold())
    folded = [word.casefold() for word in words]
    echo = folded == source_words
    if echo and language == 'vi':
        return
    try:
        evidence = _language_evidence(sample.casefold(), language)
    except providers.LanguageValidationUnavailable as error:
        warnings.append(_issue('language_uncertain', str(error)))
        return
    sentence = bool(re.search(r'[.!?。！？…][\s\W]*$', sample))
    if _named_phrase(words) and not (sentence and evidence['discovery_confidence'] >= .85):
        return
    enough_text = len(words) >= 4 or (echo and evidence['source_supported'] and len(words) >= 2)
    corroborated = (echo and language == evidence['language'] or evidence['discovery_confidence'] >= .65)
    if (enough_text and corroborated and evidence['language'] != 'vi'
            and evidence['confidence'] >= .95 and evidence['vietnamese'] <= .025):
        detected = evidence['language']
        blockers.append(_issue('source_echo' if echo else 'foreign_language',
                               f'Lời đọc còn câu thuộc ngôn ngữ “{detected}”, cần dịch sang tiếng Việt.'))
    elif echo and evidence['vietnamese'] < .5:
        warnings.append(_issue('language_uncertain', 'Lời đọc trùng lời gốc. Hãy rà soát ngôn ngữ và cách đọc.'))


def _normalizer_checks(spoken):
    try:
        actual, chunks, dropped = providers.vieneu_text_preflight(spoken)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        return False, [_issue('tts_unavailable', f'Chưa kiểm tra được chuẩn hóa VieNeu-TTS: {error}')], []
    issues = []
    if not any(providers.contains_speech(chunk) for chunk in chunks):
        issues.append(_issue('tts_empty', 'Nội dung tạo giọng sau chuẩn hóa VieNeu-TTS bị trống.'))
    if dropped:
        issues.append(_issue('tts_dropped_text', providers.vieneu_loss_message(actual, dropped)))
    spans = [{'start': start, 'end': end, 'text': actual[start:end]} for start, end in dropped]
    return True, issues, spans


def _profile(options):
    if options.get('text_profile'):
        from .text_profile import confirmed_terms, normalize_text_profile
        try:
            return normalize_text_profile(options['text_profile']), confirmed_terms(options)
        except ValueError:
            # Project option editing rejects malformed profiles. Older data
            # can still be inspected without applying unconfirmed rules.
            return None, ()
    return None, ()


def _times(segment):
    return tuple(segment.get(field) if isinstance(segment.get(field), (int, float)) and math.isfinite(segment[field]) else None
                 for field in ('start', 'end'))


def assess_text(segment, options, *, check_normalizer=False, use_manual_take=True):
    """Assess current source/display/spoken input without changing the cue."""
    options = options or {}
    source = segment.get('text', '')
    source = source if isinstance(source, str) else ''
    translation = segment.get('translation')
    translation = translation if isinstance(translation, str) else None
    source_language = options.get('source_language', 'auto')
    target_language = options.get('target_language', 'vi')
    pronunciations = options.get('pronunciations', '')
    profile, terms = _profile(options)
    option_key = digest(source_language, target_language, pronunciations, profile)
    start, end = _times(segment)
    metadata = segment.get('asr_metadata') or {}
    language = metadata.get('language', 'auto') if source_language == 'auto' else source_language
    notices = tuple(_message(segment.get(field)) for field in
                    ('asr_warning', 'source_boundary_warning', 'translation_generation_issue', 'translation_error'))
    stale = bool(segment.get('translation_stale'))
    review = bool(segment.get('translation_needs_review'))
    normalizer_version = providers.vieneu_normalizer_version()
    from .manual_audio import manual_take_status
    manual_status = manual_take_status(segment, options) if use_manual_take else None
    key = digest(VERSION, SPOKEN_TEXT_VERSION, normalizer_version, option_key,
                 source, translation, start, end, language, notices, stale, review, manual_status, segment.get('speech_override'))
    spoken = ''
    blockers, warnings = [], []
    normalizer_checked, dropped_spans = False, []
    normalizer_key = None
    asr, boundary, generation, translation_error = notices
    for code, message in (('source_asr', asr), ('source_boundary', boundary),
                          ('translation_generation', generation), ('translation_review', translation_error)):
        if message:
            warnings.append(_issue(code, message))
    if review and translation is not None and not generation and not translation_error:
        warnings.append(_issue('translation_review', 'Hãy rà soát lại nội dung bản dịch.'))
    if manual_status in ('unconfirmed', 'invalid'):
        blockers.append(_issue('manual_take_confirmation', 'Cần xác nhận lại bản thu tay phù hợp với lời đọc hiện tại.'
                               if manual_status == 'unconfirmed' else 'Bản thu tay không còn là WAV hợp lệ. Hãy nhập lại bản thu.'))

    if translation is not None:
        if stale:
            blockers.append(_issue('stale_translation', 'Lời gốc đã thay đổi. Hãy cập nhật bản dịch trước khi tạo giọng.'))
        has_speech = providers.contains_speech(source) or providers.contains_speech(translation)
        if has_speech:
            try:
                spoken = spoken_input(segment, options)
            except ValueError as error:
                blockers.append(_issue('pronunciation_rules', str(error)))
            else:
                if not providers.contains_speech(spoken):
                    blockers.append(_issue('missing_spoken_text', 'Nội dung tạo giọng cần có chữ hoặc số. Hãy sửa bản dịch hoặc cách đọc.'))
                else:
                    _language_checks(source, spoken, language, blockers, warnings)
                    previous = segment.get('speech_quality') or {}
                    normalizer_key = digest(VERSION, SPOKEN_TEXT_VERSION, normalizer_version, spoken)
                    if manual_status == 'confirmed':
                        pass  # The matching human recording does not use automatic normalization.
                    elif check_normalizer:
                        normalizer_checked, issues, dropped_spans = _normalizer_checks(spoken)
                        blockers.extend(issues)
                    elif previous.get('normalizer_key') == normalizer_key and previous.get('normalizer_checked') is True:
                        normalizer_checked = True
                        blockers.extend(issue for issue in previous.get('blockers', [])
                                        if issue.get('code') in ('tts_empty', 'tts_dropped_text'))
                        dropped_spans = previous.get('dropped_spans', [])

            cleaned_source, cleaned_translation = clean_spoken_text(source), clean_spoken_text(translation)
            for term in terms:
                if (term['translation'] and term_in_source(term['source'], source)
                        and not term_in_source(term['translation'], translation)):
                    blockers.append(_issue('confirmed_term', f'Thuật ngữ “{term["source"]}” cần dùng bản dịch đã xác nhận “{term["translation"]}”.'))
            if _NUMBER.search(cleaned_source) and _NUMBER.findall(cleaned_source) != _NUMBER.findall(cleaned_translation):
                warnings.append(_issue('numbers', 'Cách biểu diễn số khác lời gốc. Hãy đối chiếu số liệu và đơn vị.'))

    status = 'blocked' if blockers else 'pending' if translation is None else 'review' if warnings else 'ready'
    return {'version': VERSION, 'key': key, 'option_key': option_key, 'source': source, 'translation': translation,
            'source_language': source_language, 'target_language': target_language, 'pronunciations': pronunciations,
            'spoken_text': spoken, 'status': status, 'blockers': blockers, 'warnings': warnings,
            'normalizer_key': normalizer_key, 'normalizer_checked': normalizer_checked, 'dropped_spans': dropped_spans,
            'manual_take_status': manual_status}
