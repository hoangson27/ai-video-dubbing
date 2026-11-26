"""Deterministic, inspectable text passed to speech generation."""
import re
import unicodedata

SPOKEN_TEXT_VERSION = 'spoken-v1'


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
        source, spoken = source.strip(), spoken.strip()
        if not separator or not source or not spoken:
            raise ValueError(f'Cách đọc dòng {number} phải có dạng tên gốc = cách đọc.')
        identity = source.casefold()
        if identity in seen:
            raise ValueError(f'Cách đọc dòng {number} trùng tên gốc đã khai báo.')
        seen.add(identity)
        rules.append((source, spoken))
    return sorted(rules, key=lambda rule: len(rule[0]), reverse=True)


def prepare_spoken_text(text, options):
    """Apply one non-cascading literal pass, then preserve decimal digit values."""
    if not isinstance(text, str):
        raise ValueError('Nội dung tạo giọng phải là văn bản.')
    rules = validate_pronunciations(options.get('pronunciations', ''))
    if rules:
        # Every user value is escaped; replacements are returned literally too.
        patterns = [f'(?P<rule{index}>{re.escape(source)})' for index, (source, _) in enumerate(rules)]
        pattern = re.compile(r'(?<!\w)(?:' + '|'.join(patterns) + r')(?!\w)', re.IGNORECASE)
        text = pattern.sub(lambda match: rules[int(match.lastgroup[4:])][1], text)
    # VieNeu applies this same conversion before infer; store its actual input.
    return ''.join(str(unicodedata.decimal(character)) if character.isdecimal() else character for character in text)
