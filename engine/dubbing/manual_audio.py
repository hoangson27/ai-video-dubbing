"""Revision checks for user-selected recordings and their per-cue history."""
import time
import wave
from pathlib import Path

from .alignment import RATE
from .jobs import digest
from .spoken import spoken_input


def _take_revision(segment, options, spoken):
    return digest('manual-take-v1', segment.get('text'), segment.get('translation'),
                  options.get('target_language', 'vi'), spoken)


def manual_take_status(segment, options, *, spoken=None):
    if not segment.get('audio_manual'):
        return 'unconfirmed' if segment.get('manual_take_pending') else None
    translation = segment.get('translation')
    if not isinstance(translation, str) or not translation.strip() or segment.get('translation_stale'):
        return 'unconfirmed'
    if spoken is None:
        try:
            spoken = spoken_input(segment, options)
        except ValueError:
            return 'unconfirmed'
    revision = segment.get('manual_take_revision')
    if revision:
        matches = revision == _take_revision(segment, options, spoken)
    else:
        # Older recordings may have no receipt. Only a matching stored
        # reading gives evidence for continuing to use the existing choice.
        matches = bool(spoken) and spoken == segment.get('spoken_text')
    if not matches:
        return 'unconfirmed'
    path = segment.get('audio_path')
    if not path:
        return 'invalid'
    try:
        with wave.open(str(path), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE) or wav.getnframes() <= 0:
                return 'invalid'
            wav.setpos(wav.getnframes() - 1)
            return 'confirmed' if len(wav.readframes(1)) == 2 else 'invalid'
    except (OSError, ValueError, wave.Error, EOFError):
        return 'invalid'


def archive_manual_take(segment):
    path = segment.get('audio_path')
    if not segment.get('audio_manual') or not path:
        return
    history = segment.setdefault('manual_takes', [])
    revision = segment.get('manual_take_revision')
    if any(take['audio_path'] == path and take.get('revision') == revision for take in history):
        return
    history.append({'audio_path': path, 'audio_key': segment.get('audio_key'), 'revision': revision,
                    'source': segment.get('text'), 'translation': segment.get('translation'),
                    'spoken_text': segment.get('spoken_text'), 'created': time.time()})


def clear_selected_audio(segment, *, require_confirmation=True):
    archive_manual_take(segment)
    if require_confirmation and segment.get('audio_manual') and segment.get('audio_path'):
        segment['manual_take_pending'] = True
    elif not require_confirmation:
        segment.pop('manual_take_pending', None)
    segment.update(audio_path=None, audio_key=None, audio_manual=False, warning=None)
    for key in ('spoken_text', 'spoken_text_version', 'manual_take_revision', 'voice_used',
                'audio_measurement', 'audio_duration_frames', 'audio_measurement_error', 'timing_quality'):
        segment.pop(key, None)


def select_manual_take(segment, options, path, spoken):
    archive_manual_take(segment)
    revision = _take_revision(segment, options, spoken)
    segment.update(audio_path=str(path), audio_key=digest('manual-take-v1', Path(path).name, revision),
                   audio_manual=True, manual_take_revision=revision, spoken_text=spoken, warning=None)
    for key in ('voice_used', 'spoken_text_version', 'manual_take_pending'):
        segment.pop(key, None)
    archive_manual_take(segment)
