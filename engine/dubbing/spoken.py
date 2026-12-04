"""Deterministic, inspectable text passed to speech generation."""
import re
import unicodedata
from functools import lru_cache

from .text_profile import term_spans

SPOKEN_TEXT_VERSION = 'spoken-v1'
_WIDE_PUNCTUATION = str.maketrans('。！？；：', '.!?;:')
_WIDE_SEPARATORS = str.maketrans('．﹒，', '..,')
_NUMERIC_TOKEN = re.compile(r'[0-9]+(?:[.,٫٬．﹒，][0-9]+)+')
_WIDE_SENTENCE_PUNCTUATION = re.compile(r'(?<![0-9])[．﹒，]|[．﹒，](?![0-9])')
_NUMERIC_SIGN = re.compile(r'(?<![\w+−-])(?P<sign>[−＋]|[-+](?=[ \t]*[0-9]+[.,٫．﹒，][0-9]))[ \t]*(?=[0-9])')
_SPOKEN_DIGITS = ('không', 'một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín')


def ascii_decimal_digits(text):
    return ''.join(str(unicodedata.decimal(character)) if character.isdecimal() else character for character in text)


def _numeric_separator(match):
    token = match.group()
    if re.fullmatch(r'[0-9]+٫[0-9]+', token):
        whole, fraction = token.split('٫')
        if len(fraction) <= 2:
            return f'{whole},{fraction}'
        # The SDK can read decimal fractions of three digits as thousands
        # depending on the unit. This separator explicitly means decimal.
        digits = ' '.join(_SPOKEN_DIGITS[int(digit)] for digit in fraction)
        return f'{whole} phẩy {digits}'
    if re.fullmatch(r'[0-9]+[．﹒，][0-9]{1,2}', token):
        return token.translate(_WIDE_SEPARATORS)
    return token


def _numeric_sign(match):
    before = match.start() - 1
    while before >= 0 and match.string[before] in ' \t':
        before -= 1
    if before >= 0 and match.string[before].isdigit():
        return match.group()
    operand = re.search(r'[^\W\d_]+$', match.string[:before + 1])
    if operand and len(operand.group()) == 1 and (operand.group().isascii()
                                                or 'LATIN' not in unicodedata.name(operand.group(), '')):
        return match.group()
    return 'âm ' if match['sign'] in ('-', '−') else 'cộng '


def normalize_numeric_speech(text):
    """Preserve values of explicit Unicode signs and decimal separators."""
    text = ascii_decimal_digits(text).translate(str.maketrans({'％': '%', '﹪': '%', '٪': '%'}))
    text = _NUMERIC_SIGN.sub(_numeric_sign, text)
    text = _NUMERIC_TOKEN.sub(_numeric_separator, text)
    return _WIDE_SENTENCE_PUNCTUATION.sub(lambda match: match.group().translate(_WIDE_SEPARATORS), text)


@lru_cache(maxsize=2048)
def is_foreign_letter(character):
    return character.isalpha() and character != '\u02bc' and 'LATIN' not in unicodedata.name(character, '')


def clean_spoken_text(text):
    """Keep paragraph pauses while normalizing composition and spacing."""
    text = unicodedata.normalize('NFC', text).translate(_WIDE_PUNCTUATION)
    text = text.replace('\ufeff', '').replace('\u200b', ' ')
    lines = (' '.join(line.split()) for line in text.splitlines())
    return normalize_numeric_speech('\n'.join(line for line in lines if line))


def validate_pronunciations(raw):
    """Parse literal ``source = spoken form`` rules, longest source first."""
    if not isinstance(raw, str) or len(raw) > 4000:
        raise ValueError('Cách đọc phải là văn bản tối đa 4.000 ký tự.')
    rules = []
    seen = set()
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        source, separator, spoken = line.partition('=')
        source, spoken = clean_spoken_text(source), clean_spoken_text(spoken)
        if not separator or not source or not spoken:
            raise ValueError(f'Cách đọc dòng {number} phải có dạng tên gốc = cách đọc.')
        identity = source.casefold()
        if identity in seen:
            raise ValueError(f'Cách đọc dòng {number} trùng tên gốc đã khai báo.')
        seen.add(identity)
        rules.append((source, spoken))
    return sorted(rules, key=lambda rule: len(rule[0]), reverse=True)


def _word_character(character):
    return character.isalnum() or character == '_'


def _user_matches(text, rules):
    candidates = []
    for literal, reading in rules:
        for start, end in term_spans(literal, text):
            # Keep the stricter edge rule for punctuation in explicit
            # literals such as C++ or [x].
            if start and not _word_character(literal[0]) and _word_character(text[start - 1]):
                continue
            if end < len(text) and not _word_character(literal[-1]) and _word_character(text[end]):
                continue
            candidates.append((start, end, reading))
    last_end = 0
    for start, end, reading in sorted(candidates, key=lambda match: (match[0], -match[1])):
        if start >= last_end:
            yield start, end, reading
            last_end = end


def _profile_matches(text, terms, user_matches):
    candidates = {}
    for term in terms:
        spoken = clean_spoken_text(term['spoken'])
        if not spoken:
            continue
        for field in ('translation', 'source'):
            for start, end in term_spans(clean_spoken_text(term[field]), text):
                candidates.setdefault((start, end), set()).add(spoken)
    user_index, last_end = 0, 0
    for start, end in sorted(candidates, key=lambda span: (span[0], -span[1])):
        while user_index < len(user_matches) and user_matches[user_index][1] <= start:
            user_index += 1
        if start < last_end or (user_index < len(user_matches) and end > user_matches[user_index][0]):
            continue
        readings = candidates[start, end]
        if len(readings) > 1:
            raise ValueError(f'Có nhiều cách đọc đã xác nhận cho “{text[start:end]}”. Hãy khai báo một cách đọc ưu tiên.')
        yield start, end, next(iter(readings))
        last_end = end


def prepare_spoken_text(text, options, *, terms=None):
    """Replace literals from the input once, with user rules taking precedence."""
    if not isinstance(text, str):
        raise ValueError('Nội dung tạo giọng phải là văn bản.')
    if terms is None:
        if options.get('text_profile'):
            from .text_profile import confirmed_terms
            terms = confirmed_terms(options)
        else:
            terms = ()
    text = clean_spoken_text(text)
    user_rules = validate_pronunciations(options.get('pronunciations', ''))
    user_matches = list(_user_matches(text, user_rules))
    selected = [*user_matches, *_profile_matches(text, terms, user_matches)] if terms else user_matches
    if not selected:
        return text
    pieces, position = [], 0
    for start, end, replacement in sorted(selected):
        pieces.extend([text[position:start], replacement])
        position = end
    return clean_spoken_text(''.join([*pieces, text[position:]]))


def speech_input_key(segment, options):
    """Identity of inputs an approved reading must still agree with.

    Neighbors require the project-level ``refresh_speech_edits`` projection;
    these local checks also protect callers which only hold one cue.
    """
    from .jobs import digest
    from .voice_options import selected_voice
    return digest('speech-edit-input-v1', SPOKEN_TEXT_VERSION,
                  segment.get('text'), segment.get('translation'), bool(segment.get('translation_stale')),
                  segment.get('start'), segment.get('end'), selected_voice(segment, options),
                  options.get('speed', 1),
                  {field: options.get(field) for field in ('source_language', 'target_language',
                   'pronunciations', 'text_profile', 'style', 'glossary')})


def spoken_input(segment, options):
    """Prepare only translation or a current, explicitly approved speech edit.

    Proposals never participate. A stale approval is actionable rather than a
    silent fallback to different words. Call refresh_speech_edits(job) first
    when the project is available, to validate neighboring timing/context.
    """
    override = segment.get('speech_override')
    if override is not None:
        if (not isinstance(override, dict) or override.get('status') != 'approved'
                or override.get('input_key') != speech_input_key(segment, options)
                or not isinstance(override.get('text'), str) or not override['text'].strip()):
            raise ValueError('Lời đọc đã duyệt đã hết hạn vì dữ liệu thay đổi. '
                             'Hãy duyệt lại lời đọc hoặc xóa lời đọc riêng để dùng bản dịch.')
        return prepare_spoken_text(override['text'], options)
    return prepare_spoken_text(segment.get('translation'), options)
