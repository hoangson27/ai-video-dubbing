"""One frame-based time map for dubbing, picture, source audio and captions."""

from . import perf_trace
from .speech_timing import RATE


class ElasticTimeline:
    def __init__(self, source_frames, spans):
        self.source_frames = source_frames
        self.spans = []
        end = extra = 0
        for start, stop, added in spans:
            if (any(type(value) is not int for value in (start, stop, added))
                    or not end <= start < stop <= source_frames or added <= 0):
                raise ValueError('Khoảng co giãn video không hợp lệ.')
            self.spans.append((start, stop, added))
            end, extra = stop, extra + added
        self.output_frames = source_frames + extra
        if self.output_frames < 1 or 2 * self.output_frames >= 2 ** 32 - 44:
            raise ValueError('Thời lượng co giãn vượt giới hạn của WAV.')

    def at(self, frame):
        shift = 0
        for start, stop, added in self.spans:
            if frame <= start:
                break
            shift += round(added * min(frame - start, stop - start) / (stop - start))
        return frame + shift

    @perf_trace.timed("align.elastic_captions")
    def captions(self, segments):
        return [dict(row, **{field: self.at(round(row[field] * RATE)) / RATE for field in ('start', 'end')})
                for row in segments]

    def audio_parts(self):
        cursor = 0
        for start, stop, added in self.spans:
            if cursor < start:
                yield cursor, start, start - cursor
            yield start, stop, stop - start + added
            cursor = stop
        if cursor < self.source_frames:
            yield cursor, self.source_frames, self.source_frames - cursor

    @perf_trace.timed("align.elastic_video_filter")
    def video_filter(self):
        terms = [f'{added / RATE:.12f}*clip((T-{start / RATE:.12f})/{(stop - start) / RATE:.12f},0,1)'
                 for start, stop, added in self.spans]
        return "settb=AVTB,setpts=PTS-STARTPTS,setpts='PTS+(" + '+'.join(terms) + ")/TB'"


def alignment_timeline(report, duration):
    spans = report.get('elastic_spans')
    return ElasticTimeline(round(duration * RATE), spans) if spans else None
