"""Detect a recurring caption band from pixel contrast and changing glyph shapes."""
from dataclasses import dataclass

import numpy as np

from .media import input_format


@dataclass
class CaptionBand:
    frame: int
    left: int
    top: int
    right: int
    bottom: int
    strokes: np.ndarray


def caption_bands(frame, index):
    height, width = frame.shape
    offset = round(height * .55)
    image = frame[offset:]
    padded = np.pad(image, 3, mode="edge")
    center = padded[3:-3, 3:-3]
    neighbors = [padded[3 + dy:3 + dy + len(image), 3 + dx:3 + dx + width]
                 for dy, dx in ((0, -3), (0, 3), (-3, 0), (3, 0))]
    dark = np.minimum.reduce(neighbors)
    strokes = (center >= 165) & (dark <= 115) & (center.astype(np.int16) - dark >= 85)

    transitions = np.count_nonzero(strokes[:, 1:] != strokes[:, :-1], axis=1)
    rows = np.flatnonzero(transitions >= 10)
    for group in np.split(rows, np.flatnonzero(np.diff(rows) > 4) + 1):
        if not group.size:
            continue
        top, bottom = int(group[0]), int(group[-1]) + 1
        if not max(5, .012 * height) <= bottom - top <= .16 * height:
            continue
        columns = np.flatnonzero(np.count_nonzero(strokes[top:bottom], axis=0) >= 2)
        if columns.size < 8:
            continue
        left, right = int(columns[0]), int(columns[-1]) + 1
        span = right - left
        if not .07 * width <= span <= .92 * width or abs((left + right) / 2 - width / 2) > .18 * width:
            continue
        occupied = np.count_nonzero(strokes[top:bottom, left:right]) / ((bottom - top) * span)
        if .045 <= occupied <= .70:
            yield CaptionBand(index, left, top + offset, right, bottom + offset, strokes)


def subtitle_region(frames):
    if not frames:
        return None
    height, width = frames[0].shape
    offset = round(height * .55)
    bands = [band for index, frame in enumerate(frames) for band in caption_bands(frame, index)]
    clusters = [
        [band for band in bands if abs(band.bottom - anchor.bottom) <= .045 * height]
        for anchor in bands
    ]
    confirmed = []
    for cluster in sorted(clusters, key=lambda group: len({band.frame for band in group}), reverse=True):
        if len({band.frame for band in cluster}) < 3:
            break
        left, right = min(band.left for band in cluster), max(band.right for band in cluster)
        top, bottom = min(band.top for band in cluster), max(band.bottom for band in cluster)
        area = np.s_[top - offset:bottom - offset, left:right]
        first = cluster[0].strokes[area]
        # Changing glyph shapes distinguish subtitles from ordinary static labels.
        if not any(band.frame != cluster[0].frame and
                   np.count_nonzero(first & band.strokes[area]) < .60 * np.count_nonzero(first | band.strokes[area])
                   for band in cluster):
            continue
        confirmed.append((left, top, right, bottom))
    if not confirmed:
        return None
    left, top, right, bottom = confirmed[0]
    for other_left, other_top, other_right, other_bottom in confirmed[1:]:
        # Include adjacent subtitle lines, while avoiding separate text elsewhere in the picture.
        if (max(top, other_top) - min(bottom, other_bottom) <= .035 * height
                and min(right, other_right) > max(left, other_left)
                and max(bottom, other_bottom) - min(top, other_top) <= .22 * height):
            left, top = min(left, other_left), min(top, other_top)
            right, bottom = max(right, other_right), max(bottom, other_bottom)
    x = max(.02, left / width - .015)
    y = max(.52, top / height - .025)
    return (x, y, min(.98, right / width + .015) - x, min(.98, bottom / height + .025) - y)


def detect_subtitle_region(media, source, metadata):
    duration = metadata["duration"]
    count = min(24, max(6, round(duration / 2)))
    display_width, display_height = metadata["display_width"], metadata["display_height"]
    scale = 720 / max(display_width, display_height)
    width = max(16, round(display_width * scale))
    height = max(16, round(display_height * scale))
    frames = []
    for index in range(count):
        position = duration * (index + .5) / count
        pixels = media.ffmpeg([
            "-ss", str(position), *input_format(source), "-i", str(source),
            "-map", f"0:{metadata['video_index']}", "-frames:v", "1",
            "-vf", f"scale={width}:{height},format=gray", "-f", "rawvideo", "pipe:1",
        ], timeout=15)
        if len(pixels) == width * height:
            frames.append(np.frombuffer(pixels, dtype=np.uint8).reshape(height, width))
    return subtitle_region(frames)
