"""Cancellable FFmpeg composition on the video's existing, relative timeline."""
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import perf_trace
from .media import NO_WINDOW, input_format, resolve_tool
from .speech_timing import RATE

# FFmpeg's atempo rounds RATE / 24 up to a power-of-two window.
_ATEMPO_WINDOW = 1 << (RATE // 24 - 1).bit_length()


def _run(args, directory, length, checkpoint, on_progress):
    """Own and reap this child, including when a cancellation callback raises."""
    progress = directory / "progress.txt"
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [*args, "-progress", str(progress)], cwd=directory,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
            creationflags=NO_WINDOW,
        )
        previous = -1.0
        try:
            while True:
                checkpoint()
                if on_progress and progress.is_file():
                    # FFmpeg appends complete key=value batches. Ignore an incomplete tail.
                    for line in progress.read_text(encoding="utf-8", errors="replace").splitlines():
                        if line.startswith("out_time_us="):
                            try:
                                value = min(1.0, max(0.0, int(line.split("=", 1)[1]) / 1_000_000 / length))
                            except ValueError:
                                continue
                            if value > previous:
                                on_progress(value)
                                previous = value
                try:
                    result = process.wait(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
            checkpoint()
            if result:
                errors.seek(0)
                detail = errors.read().decode("utf-8", errors="replace").strip()[-3500:]
                raise RuntimeError(f"FFmpeg (mã {result}): {detail}")
            if on_progress:
                on_progress(1.0)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


@perf_trace.timed("export.validate")
def _validate(media, output, original, width, height, length, rendered, preview, timeline=None):
    exported = media.probe(output)
    if (exported["width"], exported["height"]) != (width, height):
        raise RuntimeError("Kích thước video xuất không khớp với thiết lập trình bày.")
    expected_codec = "h264" if rendered else original["codec"]
    if exported["codec"] != expected_codec:
        raise RuntimeError("Codec video xuất không khớp với thiết lập trình bày.")
    fps = original.get("fps", 0)
    tolerance = max(0.1, 1.1 / fps) if fps else 0.1
    if not exported["audio_tracks"] or abs(exported["duration"] - length) > tolerance:
        raise RuntimeError("Video xuất bị thiếu âm thanh hoặc sai thời lượng.")
    # A VFR excerpt has its own local cadence; its average need not equal the
    # average over the whole source. Full-span exports still retain that check.
    if not preview and not timeline and fps and abs(exported["fps"] - fps) > max(0.03, 0.005 * fps):
        raise RuntimeError("Tốc độ khung hình xuất khác với nguồn.")
    expected_frames = original.get("video_frames", 0) if not preview else 0
    if expected_frames and exported.get("video_frames") and exported["video_frames"] != expected_frames:
        raise RuntimeError("Số khung hình xuất khác với nguồn.")


@perf_trace.timed("align.elastic_audio_graph")
def _elastic_audio(timeline, filters):
    parts = list(timeline.audio_parts())
    inputs = ''.join(f'[source{i}]' for i in range(len(parts)))
    filters.append(f'[source_mix]asplit={len(parts)}{inputs}' if len(parts) > 1 else '[source_mix]anull[source0]')
    for i, (start, stop, length) in enumerate(parts):
        speed = (stop - start) / length
        chain = [f'atrim=start_sample={start}:end_sample={stop}', 'asetpts=PTS-STARTPTS']
        if speed < 1 and stop - start < _ATEMPO_WINDOW:
            # A shorter input can flush without emitting a frame, leaving concat without a PTS.
            chain.append(f'apad=whole_len={_ATEMPO_WINDOW}')
        while speed < .5:
            chain.append('atempo=0.5')
            speed *= 2
        if speed < 1:
            chain.append(f'atempo={speed:.12f}')
        chain.extend(('apad', f'atrim=end_sample={length}'))
        filters.append(f'[source{i}]' + ','.join(chain) + f'[part{i}]')
    outputs = ''.join(f'[part{i}]' for i in range(len(parts)))
    filters.append(f'{outputs}concat=n={len(parts)}:v=0:a=1[original]' if len(parts) > 1 else '[part0]anull[original]')


@perf_trace.timed("export.render_presentation")
def render_presentation(media, source, metadata, dubbed, destination, presentation,
                        subtitle_path=None, audio_track=None, start=0.0, duration=None,
                        checkpoint=None, on_progress=None, timeline=None):
    """Mix source-quality audio and aligned speech; optionally burn ASS or preview.

    ``audio_track`` is the absolute source stream index. Progress is a fraction
    in [0, 1]. Preview start and subtitle events share video-relative seconds.
    """
    from .presentation import normalize_presentation

    settings = normalize_presentation(presentation)
    source, dubbed, destination = Path(source).resolve(), Path(dubbed).resolve(), Path(destination).resolve()
    if destination in (source, dubbed) or destination.exists():
        raise ValueError("Đường dẫn xuất trùng tệp đã tồn tại.")
    if not source.is_file() or not dubbed.is_file():
        raise ValueError("Không tìm thấy video hoặc âm thanh đã căn chỉnh.")
    if not isinstance(start, (int, float)) or isinstance(start, bool) or not math.isfinite(start) or start < 0:
        raise ValueError("Thời điểm xem thử không hợp lệ.")
    preview = duration is not None
    source_total = metadata["duration"]
    total = timeline.output_frames / RATE if timeline else source_total
    if start >= total or (not preview and start):
        raise ValueError("Thời điểm xem thử nằm ngoài video.")
    if preview and (not isinstance(duration, (int, float)) or isinstance(duration, bool)
                    or not math.isfinite(duration) or duration <= 0):
        raise ValueError("Thời lượng xem thử không hợp lệ.")
    length = min(duration, total - start) if preview else total
    # Seek both inputs with bounded pre-roll. Two seconds warms the resampler
    # and limiter before the audible interval; ASS still sees full video time.
    origin = max(0.0, start - 2.0) if preview and not timeline else 0.0
    remaining = total - origin
    tracks = metadata.get("audio_tracks", [])
    selected = next((track for track in tracks if track["index"] == audio_track), None) if audio_track is not None else next(iter(tracks), None)
    if audio_track is not None and selected is None:
        raise ValueError("Luồng âm thanh nguồn không hợp lệ.")
    subtitles = settings["subtitles"]["enabled"]
    if subtitles and (subtitle_path is None or not Path(subtitle_path).is_file()):
        raise ValueError("Không tìm thấy phụ đề ASS để xuất video.")
    checkpoint = checkpoint or (lambda: None)
    checkpoint()
    rendered = preview or subtitles or timeline is not None
    width, height = metadata["width"], metadata["height"]
    if rendered:
        # FFmpeg autorotates decoded frames. Stream copy retains coded sizes and
        # display metadata, while filters must use the displayed orientation.
        display = metadata
        if "display_width" not in display or "display_height" not in display:
            # Existing probe-v1 artifacts predate display dimensions. Refresh
            # only this local view; saved metadata and AI checkpoints stay valid.
            checkpoint()
            display = media.probe(source)
            checkpoint()
        width = display.get("display_width", width)
        height = display.get("display_height", height)
    if preview:
        new_width = max(2, int(min(960, width) // 2) * 2)
        height = max(2, round(height * new_width / width / 2) * 2)
        width = new_width
    elif rendered:
        width, height = width + width % 2, height + height % 2

    # Keep every asset absolute in argv, with no shell expansion. The ASS filter
    # sees only a fixed safe filename in a private cwd, so drive colons, quotes,
    # commas, brackets and Unicode in the user's path never enter its parser.
    with tempfile.TemporaryDirectory(prefix=".presentation-", dir=destination.parent) as temporary:
        directory = Path(temporary)
        output = directory / ("output" + destination.suffix)
        if subtitles:
            shutil.copyfile(Path(subtitle_path), directory / "captions.ass")
        filters = []
        if selected and settings['audio']['original_volume']:
            stereo = "pan=stereo|c0=c0|c1=c0" if selected.get("channels") == 1 else "aformat=channel_layouts=stereo"
            source_label = 'source_mix' if timeline else 'original'
            source_length = source_total if timeline else remaining
            filters.append(
                f"[0:{selected['index']}]asetpts=PTS-({origin:.9f})/TB,aresample=48000:async=1:first_pts=0,{stereo},"
                f"volume={settings['audio']['original_volume'] / 100:.8f},apad,atrim=duration={source_length:.9f}[{source_label}]"
            )
            if timeline:
                _elastic_audio(timeline, filters)
        else:
            filters.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={remaining:.9f}[original]")
        filters.append(
            f"[1:a:0]asetpts=PTS-({origin:.9f})/TB,aresample=48000:async=1:first_pts=0,pan=stereo|c0=c0|c1=c0,"
            f"volume={settings['audio']['dubbed_volume'] / 100:.8f},apad,atrim=duration={remaining:.9f}[dubbed]"
        )
        filters.append(
            "[original][dubbed]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0,"
            "alimiter=limit=0.95:level=0:latency=1,"
            f"atrim=start={start - origin:.9f}:duration={length:.9f},asetpts=PTS-STARTPTS[audio]"
        )
        if rendered:
            video_filters = []
            if timeline:
                video_filters.append(timeline.video_filter())
            if subtitles:
                video_filters.append("subtitles=filename=captions.ass")
            if preview:
                video_filters.extend([f"trim=start={start:.9f}:duration={length:.9f}", "setpts=PTS-STARTPTS",
                                      f"scale={width}:{height}"])
            else:
                video_filters.extend(["setpts=PTS-STARTPTS", f"pad={width}:{height}"])
            filters.append(f"[0:{metadata['video_index']}]" + ",".join(video_filters) + "[video]")
        source_seek = ["-ss", f"{metadata['video_start'] + origin:.9f}", "-seek_timestamp", "1"] if origin else []
        dubbed_seek = ["-ss", f"{origin:.9f}"] if origin else []
        graph = ';'.join(filters)
        graph_args = ['-filter_complex', graph]
        if timeline and len(graph) > 20_000:
            (directory / 'timeline.ffgraph').write_text(graph, encoding='utf-8')
            graph_args = ['-/filter_complex', 'timeline.ffgraph']
        args = [
            resolve_tool(media.settings, "ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-n",
            "-copyts", *source_seek, "-itsoffset", f"{-metadata['video_start']:.9f}", *input_format(source), "-i", str(source),
            *dubbed_seek, "-protocol_whitelist", "file,pipe", "-f", "wav", "-i", str(dubbed),
            *graph_args, "-map", "[video]" if rendered else f"0:{metadata['video_index']}",
            "-map", "[audio]", "-map_metadata", "0", "-map_chapters", "-1",
        ]
        if rendered:
            args.extend(["-c:v", "libx264", "-preset", "fast", "-crf", "22", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough"])
            if timeline:
                args.extend(['-enc_time_base:v', '1:90000'])
        else:
            args.extend(["-c:v", "copy"])
        args.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                     "-metadata:s:a:0", "language=vie", "-disposition:a:0", "default", "-t", f"{length:.9f}"])
        if destination.suffix.lower() in (".mp4", ".mov"):
            args.extend(["-movflags", "+faststart"])
        args.append(str(output))
        encoder = "libx264" if rendered else "copy"
        perf_trace.count("export.encoder." + encoder)
        with perf_trace.span("export.ffmpeg." + encoder):
            _run(args, directory, length, checkpoint, on_progress)
        checkpoint()
        _validate(media, output, metadata, width, height, length, rendered, preview, timeline)
        checkpoint()
        # Exclusive creation never replaces another file, even in a race. Avoid
        # hard links, which Windows managed workspaces may prohibit.
        created = False
        try:
            with destination.open("xb") as published, output.open("rb") as staged:
                created = True
                while chunk := staged.read(1024 * 1024):
                    checkpoint()
                    published.write(chunk)
        except FileExistsError as error:
            raise ValueError("Đường dẫn xuất trùng tệp đã tồn tại.") from error
        except BaseException:
            if created:
                destination.unlink(missing_ok=True)
            raise
