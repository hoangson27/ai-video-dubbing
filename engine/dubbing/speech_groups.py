"""Bounded speech units without altering authoritative source cues."""
import re

from .voice_options import selected_voice

VERSION = 'speech-groups-v1'
MAX_CUES = 6
MAX_SECONDS = 12
MAX_GAP = .25
_END = re.compile(r'''[.!?。！？…]["'”’»\)\]]*$''')


def group_context_key(members, options, duration, following=None):
    from .jobs import digest
    from .spoken import speech_input_key
    return digest(VERSION, [(row['id'], speech_input_key(row, options),
                             {field: (row.get('speech_override') or {}).get(field) for field in ('text', 'status', 'input_key', 'context_key')},
                             row.get('audio_key')) for row in members], duration,
                  following['start'] if following else None, bool(options.get('fit_speech_to_cues')))


def eligible_groups(segments, options, blocked_ids):
    ordered = sorted(segments, key=lambda row: (row['start'], row['end']))
    overlapping = set()
    furthest = None
    for row in ordered:
        if furthest is not None and row['start'] < furthest['end']:
            overlapping.update((row['id'], furthest['id']))
        if furthest is None or row['end'] > furthest['end']:
            furthest = row

    def eligible(row):
        return (row['id'] not in overlapping and not row.get('audio_manual')
                and not row.get('manual_take_pending') and not row.get('translation_stale')
                and not (row.get('speech_quality') or {}).get('blockers')
                and isinstance(row.get('translation'), str) and bool(row['translation'].strip()))

    groups, current = [], []
    def finish():
        if len(current) > 1 and any(row['id'] in blocked_ids for row in current):
            groups.append(list(current))
        current.clear()
    for row in ordered:
        if not eligible(row):
            finish()
            continue
        previous = current[-1] if current else None
        if previous is not None and (len(current) >= MAX_CUES
                or row['end'] - current[0]['start'] > MAX_SECONDS
                or row['start'] - previous['end'] > MAX_GAP
                or selected_voice(row, options) != selected_voice(previous, options)
                or _END.search(previous.get('translation', '').rstrip())):
            finish()
        current.append(row)
    finish()
    return groups
