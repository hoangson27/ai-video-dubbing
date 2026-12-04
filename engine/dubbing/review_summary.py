"""Boolean projection of src/review.ts warnings for cue-free project listings.

Keep the shared review-summary fixture and cross-runtime contract test in sync
when warning rules change. Pronunciation rules are compiled once per project.
"""
import re

# ECMAScript trim differs from Python strip for BOM and some control characters.
_TRIM = '\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_ADVISORIES = ('translation_generation_issue', 'translation_error', 'asr_warning', 'duration_warning', 'warning')


def _message(value):
    return value.strip(_TRIM) if isinstance(value, str) else ''


def _contains_speech(text):
    return isinstance(text, str) and any(character.isalnum() for character in text)


def _pronunciations(raw):
    if not isinstance(raw, str) or len(raw) > 4000:
        raise ValueError('Invalid pronunciation configuration')
    rules, seen = [], set()
    for line in re.split(r'\r?\n', raw):
        if not _message(line):
            continue
        source, separator, spoken = line.partition('=')
        source, spoken = _message(source), _message(spoken)
        if not separator or not source or not spoken:
            raise ValueError('Invalid pronunciation rule')
        # Match the existing UI case folding, rather than Python's broader fold.
        identity = source.lower().replace('ß', 'ss').replace('ſ', 's').replace('ς', 'σ')
        if identity in seen:
            raise ValueError('Duplicate pronunciation rule')
        seen.add(identity)
        rules.append((source, spoken))
    rules.sort(key=lambda rule: len(rule[0]), reverse=True)
    alternatives = '|'.join(f'(?P<rule{index}>{re.escape(source)})' for index, (source, _) in enumerate(rules))
    expression = re.compile(r'(?<!\w)(?:' + alternatives + r')(?!\w)', re.IGNORECASE) if rules else None
    return rules, expression


def review_count(segments, options):
    """Count cues with any UI warning, including saved empty model results."""
    try:
        rules, expression = _pronunciations((options or {}).get('pronunciations', ''))
        invalid_pronunciations = False
    except ValueError:
        rules, expression, invalid_pronunciations = [], None, True

    def needs_review(segment):
        timing = segment.get('timing_quality')
        structured_timing = isinstance(timing, dict)
        if (structured_timing and timing.get('status') not in ('stale', 'pending')
                and any(issue.get('severity') in ('warning', 'error') for issue in timing.get('findings', []))):
            return True
        quality = segment.get('speech_quality')
        if isinstance(quality, dict) and (quality.get('blockers') or [issue for issue in quality.get('warnings', [])
                if not structured_timing or issue.get('code') not in ('timing', 'duration')]):
            return True
        if any(_message(segment.get(field)) for field in _ADVISORIES
               if not structured_timing or field not in ('duration_warning', 'warning')):
            return True
        text = segment.get('translation')
        if not isinstance(text, str):
            return False  # Waiting cues are not warnings without an advisory.
        if invalid_pronunciations or segment.get('translation_stale') or segment.get('translation_needs_review'):
            return True
        if isinstance(segment.get('text'), str) and not _contains_speech(segment['text']) and not _contains_speech(text):
            return False
        spoken = expression.sub(lambda match: rules[int(match.lastgroup[4:])][1], text) if expression else text
        return not _contains_speech(spoken)

    return sum(needs_review(segment) for segment in segments)
