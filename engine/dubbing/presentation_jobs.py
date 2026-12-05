"""Short project-owned previews of the exact export presentation."""
import uuid
from pathlib import Path

from .elastic_timing import alignment_timeline
from .jobs import digest, fingerprint
from .presentation import normalize_presentation, presentation_key, write_subtitles
from .speech_timing import RATE


def prepare_presentation_preview(engine, job, request):
    engine.preflight_speech(job)
    alignment = request.get('alignment', 'current')
    if alignment not in ('before', 'current'):
        raise ValueError('Bản đồng bộ để xem thử không hợp lệ.')
    if not job.get('metadata'):
        raise ValueError('Chạy bước đồng bộ âm thanh trước khi xem thử bản phối.')
    if alignment == 'before':
        dubbed = Path(job['artifacts'].get('alignment_before', ''))
        if not dubbed.is_file():
            raise ValueError('Bản đồng bộ trước điều chỉnh không còn khả dụng.')
    else:
        engine.preflight_timing(job)
        if not engine.valid_stage(job, 'align'):
            raise ValueError('Cần cập nhật giọng và đồng bộ âm thanh trước khi xem thử bản phối.')
        dubbed = Path(job['artifacts']['dubbed'])
    presentation = normalize_presentation(request.get('presentation', job.get('presentation')))
    total = job['metadata']['duration']
    start = request.get('start', 0.0)
    duration = request.get('duration', 10.0)
    for value in (start, duration):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('Khoảng xem thử không hợp lệ.')
    if not 0 <= start < total or not 0 < duration <= 15:
        raise ValueError('Chọn mốc trong video và thời lượng xem thử tối đa 15 giây.')
    duration = min(duration, total - start)
    timeline = alignment_timeline(job['alignment_receipt']['report'], total) if alignment == 'current' else None
    segments = timeline.captions(job['segments']) if timeline else job['segments']
    if timeline:
        start = timeline.at(round(start * RATE)) / RATE
    source = engine.source_for(job)
    key = digest('presentation-preview-v1', job.get('source_sha256', fingerprint(source)), fingerprint(dubbed),
                 job['options'].get('audio_track'), presentation_key(presentation), start, duration,
                 [(item['id'], item['start'], item['end'], item.get('translation')) for item in job['segments']])
    if timeline:
        key = digest(key, timeline.spans)
    directory = engine.jobs.directory(job['id']) / '06-aligned'
    output = directory / f'presentation-preview-{key[:24]}.mp4'
    if not output.is_file():
        token = uuid.uuid4().hex
        candidate = directory / f'.presentation-preview-{token}.part.mp4'
        captions = directory / f'.presentation-preview-{token}.ass'
        try:
            write_subtitles(segments, presentation, captions)
            engine.media.mux(source, job['metadata'], dubbed, candidate, presentation=presentation,
                             subtitle_path=captions, audio_track=job['options'].get('audio_track'),
                             start=start, duration=duration, checkpoint=engine.checkpoint,
                             **({'timeline': timeline} if timeline else {}),
                             on_progress=lambda value: engine.progress('preview', value * 100, 'Đang tạo bản xem thử.'))
            engine.source_for(job)
            engine.checkpoint()
            candidate.replace(output)
        finally:
            candidate.unlink(missing_ok=True)
            captions.unlink(missing_ok=True)
    job['artifacts']['presentation_preview'] = str(output)
