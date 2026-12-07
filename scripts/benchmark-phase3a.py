"""Benchmark the bundled export command without changing the production encoder."""

import argparse
import ctypes
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from array import array
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
FFMPEG = REPO / '.dev/tools/ffmpeg/bin/ffmpeg.exe'
FFPROBE = FFMPEG.with_name('ffprobe.exe')
D0 = REPO / '.verification/p0-d0-323mzijs/fixture'
LOGS = REPO / '.verification/phase3a'
CPU_ARGS = ['-c:v', 'libx264', '-preset', 'fast', '-crf', '22']
SAFE_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
sys.path.insert(0, str(REPO/'engine'))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf8')


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def command(args, *, cwd=None, timeout=900, check=True):
    result = subprocess.run([str(a) for a in args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                            encoding='utf-8', errors='replace', timeout=timeout, creationflags=SAFE_FLAGS)
    if check and result.returncode:
        raise RuntimeError(result.stderr[-4000:])
    return result


def ffmpeg(*args, cwd=None, quiet=True):
    return command([FFMPEG, '-hide_banner', '-nostdin', *(['-v', 'error'] if quiet else []), *args], cwd=cwd)


def probe(path, *entries):
    return json.loads(command([FFPROBE, '-v', 'error', *entries, '-of', 'json', path]).stdout)


def nvenc(config):
    preset, cq = config.split('-')
    args = ['-c:v', 'h264_nvenc', '-preset', preset, '-tune', 'hq', '-rc', 'vbr', '-cq', cq,
            '-b:v', '0', '-profile:v', 'high']
    if preset in ('p5', 'p7'):
        args += ['-spatial-aq', '1', '-temporal-aq', '1', '-rc-lookahead', '20']
    if preset == 'p7':
        args += ['-multipass', 'qres']
    return args


class ProcessMemory(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
        (field, ctypes.c_size_t) for field in ('peak', 'working', 'quota_peak_paged', 'quota_paged',
                                               'quota_peak_nonpaged', 'quota_nonpaged', 'pagefile', 'peak_pagefile')]


class SystemMemory(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
        (field, ctypes.c_ulonglong) for field in ('total', 'available', 'page_total', 'page_available',
                                                  'virtual_total', 'virtual_available', 'extended')]


if os.name == 'nt':
    _get_memory = ctypes.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
    _get_memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD)
    _get_memory.restype = wintypes.BOOL


def memory(handle):
    if os.name != 'nt':
        return None
    value = ProcessMemory()
    value.cb = ctypes.sizeof(value)
    ok = _get_memory(wintypes.HANDLE(handle), ctypes.byref(value), value.cb)
    return int(value.peak) if ok else None


def system_memory():
    if os.name != 'nt':
        return None
    value = SystemMemory()
    value.length = ctypes.sizeof(value)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(value)):
        return [int(value.total), int(value.available)]
    return None


def process_cpu(handle):
    if os.name != 'nt':
        return None
    times = [wintypes.FILETIME() for _ in range(4)]
    if ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(handle), *(ctypes.byref(t) for t in times)):
        return sum((t.dwHighDateTime << 32) + t.dwLowDateTime for t in times[2:]) / 10_000_000
    return None


def gpu():
    program = shutil.which('nvidia-smi')
    if not program:
        return None
    result = command([program, '--query-gpu=memory.used,memory.free,utilization.gpu,utilization.encoder,utilization.decoder',
                      '--format=csv,noheader,nounits', '-i', '0'], timeout=3, check=False)
    if result.returncode:
        return None
    values = result.stdout.strip().split(', ')
    return [int(x) if x.isdecimal() else None for x in values] if len(values) == 5 else None


def progress(directory):
    path = directory/'progress.txt'
    fields = ('frame', 'fps', 'out_time_us', 'speed', 'progress')
    if not path.exists():
        return {}
    return {k: v.strip() for row in path.read_text(encoding='utf8').splitlines()
            if '=' in row for k, v in [row.split('=', 1)] if k in fields}


def run_render_command(original, args, directory, length, checkpoint, on_progress, config, observation):
    from dubbing import presentation_media

    supplied = list(args)
    index = supplied.index('-c:v')
    if config not in ('A', 'copy'):
        assert supplied[index:index+len(CPU_ARGS)] == CPU_ARGS
        supplied[index:index+len(CPU_ARGS)] = nvenc(config)
    elif config == 'copy':
        assert supplied[index:index+2] == ['-c:v', 'copy']
    else:
        assert supplied[index:index+len(CPU_ARGS)] == CPU_ARGS

    graph = (directory/'timeline.ffgraph').read_text(encoding='utf8') if '-/filter_complex' in args else args[args.index('-filter_complex')+1]
    subtitles = directory/'captions.ass'
    observation.update(argv=supplied, graph=graph, graph_sha256=hashlib.sha256(graph.encode()).hexdigest(),
                       ass_sha256=hashlib.sha256(subtitles.read_bytes()).hexdigest() if subtitles.is_file() else None,
                       video_duration=length, gpu_before=gpu(), samples=[])
    observation['temporary_before'] = sum(path.is_file() for path in directory.iterdir())
    process = None
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            try:
                observation['samples'].append(dict(gpu=gpu(), ram=system_memory()))
            except (OSError, subprocess.TimeoutExpired):
                pass
            stop.wait(.65)

    def spawn(*values, **opts):
        nonlocal process
        process = subprocess.Popen(*values, **opts)
        return process

    child_api = SimpleNamespace(Popen=spawn, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired)
    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    started = time.perf_counter()
    try:
        with patch.object(presentation_media, 'subprocess', child_api):
            original(supplied, directory, length, checkpoint, on_progress)
    finally:
        observation['ffmpeg_s'] = time.perf_counter() - started
        stop.set()
        monitor.join()
        observation['progress'] = progress(directory)
        observation['exit_code'] = process.returncode if process is not None else None
        if process is not None and os.name == 'nt':
            observation['ffmpeg_peak_bytes'] = memory(int(process._handle))
            observation['ffmpeg_cpu_s'] = process_cpu(int(process._handle))
        observation['gpu_after'] = gpu()


def d0_project(scratch):
    from dubbing.jobs import fingerprint
    from dubbing.pipeline import Engine
    from dubbing.timing_workflow import alignment_input_key

    directory = scratch/'fixture'
    directory.mkdir()
    for name in ('project.json', '.dubbing-project'):
        shutil.copy2(D0/name, directory/name)
    for name in ('01-source', '05-voice', '06-aligned'):
        shutil.copytree(D0/name, directory/name)
    settings = dict(ffmpeg_path=str(FFMPEG), ffprobe_path=str(FFPROBE), output_format='mp4',
                    tts_model_path=str(REPO/'.dev/models/vieneu'))
    engine = Engine(scratch, settings, None, lambda _: None)
    job = engine.jobs.open_project(directory)
    # The frozen archive uses an external original. Use the exact prepared video
    # as the scratch source and rebind only relocation-dependent receipt keys.
    prepared = Path(job['artifacts']['subtitle_clean_source'])
    job.update(source=str(prepared), fingerprint=fingerprint(prepared), output=None, exports=[],
               status='ready', pending_output=None)
    job.pop('pending_output')
    job['settings'].update(settings, projects_dir=str(scratch/'projects'))
    job['alignment_receipt']['input_key'] = alignment_input_key(job)
    job['stages']['align']['key'] = engine.stage_key(job, 'align')
    engine.jobs.save(job)
    return engine, job


def d0_export(root, label, config):
    from dubbing import perf_trace, presentation_media
    from dubbing.jobs import exclusive, file_digest

    scratch = root/label
    scratch.mkdir()
    engine, job = d0_project(scratch)
    digest = file_digest(engine.source_for(job))
    report = job['alignment_receipt']['report']
    observation = dict(workload='W3-D0', config=config, source_sha256=digest, samples=[], cues=len(job['segments']),
                       alignment_spans=report.get('elastic_spans'),
                       grouped_slots=sum(len(slot['segment_ids'])>1 for slot in report['slots']))
    original = presentation_media._run
    trace = perf_trace.Trace()

    def execute(args, directory, length, checkpoint, on_progress):
        shutil.copy2(directory/'captions.ass', scratch/'captions.ass')
        run_render_command(original, args, directory, length, checkpoint, on_progress, config, observation)

    def send(event):
        with perf_trace.span('cli.json_encode'):
            data = json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf8')
        perf_trace.count('cli.events.' + event['type'])
        perf_trace.count('cli.bytes.' + event['type'], len(data) + 2)

    engine.send = send
    start = time.perf_counter()
    try:
        with exclusive(scratch), patch.object(presentation_media, '_run', execute), perf_trace.capture(trace):
            with engine.working(job, timed=True):
                engine.stage_mux(job)
                job['status'] = 'completed'
            perf_trace.sample_process_peak()
        observation.update(wall_s=time.perf_counter()-start, trace=trace.document(), output=job['output'],
                           size=Path(job['output']).stat().st_size, status='PASS')
    except Exception as error:
        observation.update(wall_s=time.perf_counter()-start, trace=trace.document(), status='FAIL', error=str(error))
    directory = scratch/'fixture/07-output'
    observation['captions'] = str(scratch/'captions.ass')
    observation['temporary_left'] = sum(1 for p in directory.iterdir() if p.name.startswith(('.dub-', '.presentation-')))
    save(LOGS/f'{label}.json', observation)
    print(label, observation['status'], observation.get('wall_s'), observation.get('ffmpeg_s'), observation.get('error', ''), flush=True)
    return observation


def generate_short(root, *, real=False, width=1280, height=720, rotation=False, vfr=False, complex_scene=False, seconds=10):
    from dubbing.jobs import read_json

    source = root/'source.mp4'
    if source.exists():
        return source
    coded = root/'coded.mp4' if rotation else source
    if real:
        manifest = read_json(D0/'project.json')
        input_video = D0/manifest['artifacts']['subtitle_clean_source']
        ffmpeg('-ss', '110', '-i', input_video, '-t', seconds, '-map', '0:v:0', '-map', '0:a:0',
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-n', source)
        return source
    markers = (0.6, seconds/2, seconds-.8)
    flashes = '+'.join(f'between(t,{at:.3f},{at+.13:.3f})' for at in markers)
    # Darken the static upper strip and mark known source instants in white.
    video = 'drawbox=x=16:y=16:w=32:h=32:c=black:t=fill,'
    video += f"drawbox=x=16:y=16:w=32:h=32:c=white:t=fill:enable='{flashes}'"
    if complex_scene:
        video = 'eq=brightness=-0.15:saturation=0.72,noise=alls=8:allf=t+u:all_seed=17,' + video
    if vfr:
        video += ",select='not(mod(n,2))+not(mod(n,5))'"
    ffmpeg('-f', 'lavfi', '-i', f'testsrc2=s={width}x{height}:r=30:d={seconds}',
           '-f', 'lavfi', '-i', f'sine=f=311:r=48000:d={seconds}', '-vf', video, '-fps_mode', 'passthrough',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p',
           '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
           '-c:a', 'aac', '-shortest', '-n', coded)
    if rotation:
        ffmpeg('-display_rotation', '90', '-i', coded, '-c', 'copy', '-n', source)
        coded.unlink()
    return source


def cue_wav(path, duration, markers):
    rate = 48_000
    PCM = array('h', [0]) * round(duration*rate)
    for at in markers:
        start = round(at*rate)
        for i in range(min(7_680, len(PCM)-start)):
            PCM[start+i] = round(14_000*math.sin(2*math.pi*901*i/rate))
    with wave.open(str(path), 'wb') as track:
        track.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        track.writeframes(PCM.tobytes())


def short_fixture(root, workload):
    from dubbing.elastic_timing import ElasticTimeline
    from dubbing.media import Media
    from dubbing.presentation import write_subtitles

    directory = root/(workload+'-fixture')
    directory.mkdir(exist_ok=True)
    media = Media({'ffmpeg_path':str(FFMPEG), 'ffprobe_path':str(FFPROBE)})
    size = {'W4-rotation': (1920, 1080), 'W4-landscape': (1920,1080), 'W4-4k': (3840, 2160)}.get(workload, (1280, 720))
    requested = 5 if workload == 'W4-4k' else 10
    real = workload in ('W1', 'calibration')
    source = generate_short(directory, real=real, width=size[0], height=size[1],
                            rotation=workload == 'W4-rotation', vfr=workload == 'W4-rotation',
                            complex_scene=workload == 'W5', seconds=requested)
    meta = media.probe(source)
    source_markers = (.6, requested/2, requested-.8)
    timeline = None
    if workload == 'W2':
        timeline = ElasticTimeline(round(meta['duration']*48000), [(96_000, 144_000, 21_600), (288_000, 336_000, 18_000)])
    marks = [timeline.at(round(t*48000))/48000 if timeline else t for t in source_markers]
    duration = timeline.output_frames/48_000 if timeline else meta['duration']
    dubbed = directory/'dubbed.wav'
    if not dubbed.exists():
        cue_wav(dubbed, duration, marks)
    enabled = workload not in ('W0', 'W2')
    presentation = {'subtitles': {'enabled': enabled, 'font_family': 'Arial', 'font_size': 46 if real else 34},
                    'audio': {'original_volume': 85, 'dubbed_volume': 100}}
    captions = directory/'captions.ass'
    if enabled and not captions.exists():
        text = ['Tiếng Việt có dấu, chữ nhỏ và đường viền.',
                'Người kể chuyện đi qua vùng tối, ánh sáng dịu.',
                'Chuyển động nhanh. Kiểm tra dấu hỏi, dấu ngã.']
        segments = [dict(id=str(i), start=t-.32, end=min(duration,t+.82), translation=phrase)
                    for i,(t,phrase) in enumerate(zip(marks,text,strict=True))]
        write_subtitles(segments, presentation, captions, directory/'captions.srt')
    return SimpleNamespace(directory=directory, media=media, source=source, metadata=meta, dubbed=dubbed,
                           presentation=presentation, captions=captions, timeline=timeline, marks=marks,
                           visual_markers=not real and workload != 'W4-rotation')


def short_export(root, fixture, workload, label, config, *, suffix='.mp4'):
    from dubbing import perf_trace, presentation_media
    from dubbing.jobs import file_digest

    output = root/(label+suffix)
    evidence = dict(workload=workload, config=config, source_sha256=file_digest(fixture.source),
                    source=str(fixture.source), dubbed=str(fixture.dubbed),
                    captions=str(fixture.captions), markers=fixture.marks, visual_markers=fixture.visual_markers,
                    alignment_spans=fixture.timeline.spans if fixture.timeline else None)
    trace = perf_trace.Trace()
    original = presentation_media._run
    elapsed = None

    def execute(args, directory, length, checkpoint, on_progress):
        run_render_command(original, args, directory, length, checkpoint, on_progress, config, evidence)

    start = time.perf_counter()
    try:
        with patch.object(presentation_media, '_run', execute), perf_trace.capture(trace):
            presentation_media.render_presentation(fixture.media, fixture.source, fixture.metadata, fixture.dubbed,
                output, fixture.presentation, subtitle_path=fixture.captions if fixture.captions.is_file() else None,
                timeline=fixture.timeline, on_progress=lambda _: None)
            perf_trace.sample_process_peak()
        elapsed = time.perf_counter()-start
        evidence.update(status='PASS', output=str(output), size=output.stat().st_size)
        if config == 'copy':
            audit_start = time.perf_counter()
            evidence['packet_equal'] = fixture.media.packet_digest(fixture.source) == fixture.media.packet_digest(output)
            evidence['packet_audit_s'] = time.perf_counter()-audit_start
    except Exception as error:
        evidence.update(status='FAIL', error=str(error))
    evidence.update(wall_s=elapsed if elapsed is not None else time.perf_counter()-start, trace=trace.document())
    # Capture worker wall separately from the stream-copy packet audit.
    evidence['temporary_left'] = len(list(root.glob('.presentation-*')))
    save(LOGS/f'{label}.json', evidence)
    print(label, evidence['status'], round(evidence['wall_s'],3), evidence.get('error',''), flush=True)
    return evidence


def frame_pts(path):
    packet_info = probe(path, '-select_streams', 'v:0', '-show_packets',
                        '-show_entries', 'packet=pts_time,dts_time,duration_time')
    packets = packet_info['packets']
    ordered = sorted(float(packet['pts_time']) for packet in packets if 'pts_time' in packet)
    dts = [float(packet['dts_time']) for packet in packets if 'dts_time' in packet]
    return ordered, all(before < after for before, after in zip(dts, dts[1:]))


def caption_times(path):
    def seconds(value):
        h,m,s = value.split(':')
        return int(h)*3600+int(m)*60+float(s)
    times = []
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('Dialogue: '):
                fields = line.split(',', 9)
                times.append((seconds(fields[1]), seconds(fields[2])))
    return times


def sample_windows(pts, captions):
    from bisect import bisect_left

    windows = []
    times = caption_times(Path(captions))
    centers = [(a+b)/2 for a,b in times]
    for fraction in (.06, .50, .92):
        t = pts[-1]*fraction
        if centers:
            t = min(centers, key=lambda center: abs(center-t))
        i = min(len(pts)-6, max(6, bisect_left(pts,t)))
        windows.append((i-5,i+5))
    return windows


def filter_selection(windows):
    expression = '+'.join(f'between(n,{a},{b})' for a,b in windows)
    return f"select='{expression}',format=yuv420p,settb=1/1000,setpts=N*40"


def lossless_reference(case, directory, windows, *, name='reference.mkv'):
    graph = (case['graph']+';[audio]anullsink;[video]'+filter_selection(windows)+'[ref]')
    (directory/'reference.ffgraph').write_text(graph, encoding='utf8')
    capture = directory/name
    if not capture.is_file():
        args = case['argv']
        limit = args.index('-filter_complex') if '-filter_complex' in args else args.index('-/filter_complex')
        command([*args[:limit], '-/filter_complex', 'reference.ffgraph', '-map', '[ref]', '-c:v', 'ffv1', '-g', '1',
                 '-threads', '4', '-enc_time_base:v', '1:1000', '-fps_mode', 'passthrough', '-f', 'matroska', capture],
                cwd=directory)
    return capture


def correctness(case, reference=None, *, exact_decode=False):
    output = Path(case['output'])
    streams = probe(output, '-show_streams', '-show_format')
    v = next(s for s in streams['streams'] if s['codec_type']=='video')
    a = next(s for s in streams['streams'] if s['codec_type']=='audio')
    pts, monotone = frame_pts(output)
    assert pts and monotone and len(set(pts)) == len(pts)
    assert a['sample_rate']=='48000' and a['channels']==2
    assert v['codec_name']=='h264' and (v['pix_fmt']=='yuv420p' or case['config']=='copy')
    tolerance = .10
    expected = case['video_duration']
    assert abs(float(streams['format']['duration'])-expected) <= tolerance
    inputs = [case['argv'][i+1] for i,n in enumerate(case['argv']) if n=='-i']
    source_pts, _ = frame_pts(inputs[0])
    assert len(pts) == len(source_pts), (len(pts),len(source_pts))
    def duration(s):
        value=s.get('duration', streams['format']['duration'])
        return float(value)
    if exact_decode:
        ffmpeg('-xerror', '-i', output, '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', os.devnull)
    selected = [pts[int((len(pts)-1)*fraction)] for fraction in (0,.5,1)]
    result = dict(frames=len(pts), video_duration=duration(v), audio_duration=duration(a), positions=selected,
                  width=v['width'], height=v['height'], sar=v.get('sample_aspect_ratio'), dar=v.get('display_aspect_ratio'),
                  fps=v.get('avg_frame_rate'), pix_fmt=v['pix_fmt'], color=[v.get(k) for k in
                       ('color_range','color_space','color_transfer','color_primaries')],
                  rotation=v.get('side_data_list',[]), format=streams['format']['format_name'],
                  audio_hash=ffmpeg('-i',output,'-map','0:a:0','-acodec','pcm_s16le','-f','hash','-hash','sha256','-').stdout.strip(),
                  video_bitrate=v.get('bit_rate'), audio_bitrate=a.get('bit_rate'), monotone_dts=monotone,
                  ffprobe_size=int(streams['format']['size']), subtitle_events=len(caption_times(Path(case['captions']))),
                  video_pts_sha256=hashlib.sha256(json.dumps(pts).encode()).hexdigest())
    if case.get('alignment_spans'):
        from dubbing.elastic_timing import ElasticTimeline
        source_end = expected - sum(span[2] for span in case['alignment_spans'])/48_000
        timeline = ElasticTimeline(round(source_end*48_000), case['alignment_spans'])
        predicted = [timeline.at(round((t-source_pts[0])*48_000))/48_000 for t in source_pts]
        result['max_timeline_error_s'] = max(abs(a-b) for a,b in zip(predicted,pts,strict=True))
        assert result['max_timeline_error_s'] < .002, result
    if case.get('visual_markers'):
        result['av_markers'] = marker_sync(output, pts, case['markers'])
    if reference:
        expected_pts, _ = frame_pts(reference['output'])
        assert len(expected_pts) == len(pts)
        result['max_pts_delta_s'] = max(abs(a-b) for a,b in zip(expected_pts,pts,strict=True))
        # MP4 and MKV use distinct muxer timebases. A/B uses the same one.
        assert result['max_pts_delta_s'] < .002, result
        assert (result['width'],result['height'],result['sar'],result['dar'],result['color'],result['rotation']) == (
            reference['_check']['width'],reference['_check']['height'],reference['_check']['sar'],
            reference['_check']['dar'],reference['_check']['color'],reference['_check']['rotation']), result
        assert result['audio_hash']==reference['_check']['audio_hash'], result
        assert case['graph_sha256']==reference['graph_sha256'] and case['ass_sha256']==reference['ass_sha256']
    return result


def marker_sync(output, pts, marks):
    binary = subprocess.run([FFMPEG,'-hide_banner','-v','error','-nostdin','-i',output,'-map','0:v:0',
                             '-vf','crop=32:32:16:16,scale=1:1,format=gray','-fps_mode','passthrough',
                             '-c:v','rawvideo','-threads','1','-f','rawvideo','-'],
                            capture_output=True, check=True, timeout=90, creationflags=SAFE_FLAGS).stdout
    assert len(binary)==len(pts), (len(binary),len(pts))
    pcm = subprocess.run([FFMPEG,'-hide_banner','-v','error','-nostdin','-i',output,'-map','0:a:0',
                          '-ac','1','-ar','48000','-f','s16le','-'],
                         capture_output=True, check=True, timeout=60, creationflags=SAFE_FLAGS).stdout
    samples = array('h')
    samples.frombytes(pcm)
    measured = []
    for anchor in marks:
        flashed = next((t for t,value in zip(pts,binary,strict=True) if anchor-.10<=t<=anchor+.13 and value>200), None)
        audible = next((i/48_000 for i in range(round((anchor-.10)*48_000),round((anchor+.13)*48_000))
                        if abs(samples[i])>6_000), None)
        assert flashed is not None and audible is not None, (anchor,flashed,audible)
        delta = abs(flashed-audible)
        assert delta < .065, (anchor,flashed,audible)
        measured.append([anchor,flashed,audible,delta])
    return measured


def quality(case, reference, directory, windows):
    inputs = ['[0:v]'+filter_selection(windows)+'[content]', '[1:v]settb=1/1000,setpts=N*40[ref]']
    base = ';'.join([*inputs, '[content]split=3[c1][c2][c3]', '[ref]split=3[r1][r2][r3]',
                    '[c1][r1]psnr[p]', '[c2][r2]ssim[s]', '[c3][r3]libvmaf=n_threads=4:log_fmt=json:log_path=vmaf.json[v]'])
    response = ffmpeg('-loglevel', 'info', '-i', case['output'], '-i', reference, '-filter_complex', base,
                      '-map', '[p]', '-map', '[s]', '-map', '[v]', '-an', '-f', 'null', os.devnull, cwd=directory, quiet=False)
    data = read(directory/'vmaf.json')
    values = [frame['metrics']['vmaf'] for frame in data['frames']]
    lengths = [b-a+1 for a,b in windows]
    assert len(values)==sum(lengths), (len(values),sum(lengths))
    start=0
    means=[]
    for count in lengths:
        means.append(sum(values[start:start+count])/count)
        start += count
    psnr = re.findall('average:([0-9.]+|inf)',response.stderr)[-1]
    return dict(psnr=float(psnr) if psnr!='inf' else None, ssim=float(re.findall('All:([0-9.]+)',response.stderr)[-1]),
                vmaf=data['pooled_metrics']['vmaf']['mean'], vmaf_windows=means, frames=len(values))


def evaluate(root, label, baseline_label, candidate_labels):
    work = root/label
    work.mkdir(exist_ok=True)
    baseline = read(LOGS/(baseline_label+'.json'))
    if baseline['status'] != 'PASS':
        raise RuntimeError(baseline.get('error'))
    baseline['_check'] = correctness(baseline, exact_decode=True)
    pts, _ = frame_pts(baseline['output'])
    windows=sample_windows(pts,baseline['captions'])
    captions = Path(baseline['captions'])
    if captions.is_file():
        shutil.copy2(captions, work/'captions.ass')
    ref = lossless_reference(baseline, work, windows)
    rows = []
    for name in [baseline_label,*candidate_labels]:
        case = read(LOGS/(name+'.json')) if name != baseline_label else baseline
        record=dict(label=name,config=case['config'],status=case['status'])
        if case['status']=='PASS':
            segment=work/name
            segment.mkdir(exist_ok=True)
            try:
                record['validation']=case['_check'] if name==baseline_label else correctness(case, baseline, exact_decode=True)
                record['metrics']=quality(case, ref, segment, windows)
            except (RuntimeError,AssertionError,ValueError,KeyError,IndexError,subprocess.SubprocessError) as error:
                record.update(status='FAIL', error=str(error))
        else:
            record['error']=case.get('error')
        rows.append(record)
        print(name,record['status'],record.get('metrics') or record.get('error'),flush=True)
        save(LOGS/(label+'.json'),dict(windows=windows,reference=str(ref),rows=rows))


def isolate(root, label, baseline_label, configs):
    """Measure raw-frame encode and the unchanged production graph without a video encoder."""
    work = root/label
    work.mkdir()
    case = read(LOGS/(baseline_label+'.json'))
    (work/'captions.ass').write_bytes(Path(case['captions']).read_bytes())
    graph = work/'isolation.ffgraph'
    graph.write_text(case['graph'],encoding='utf8')
    before = case['argv']
    limit = before.index('-filter_complex') if '-filter_complex' in before else before.index('-/filter_complex')
    rows = []

    def measure(name, argv):
        marker = work/'progress.txt'
        marker.unlink(missing_ok=True)
        started = time.perf_counter()
        executed = command([*argv,'-progress',marker],cwd=work)
        elapsed = time.perf_counter()-started
        rows.append(dict(name=name,wall_s=elapsed,progress=progress(work),exit_code=executed.returncode))
        print(name,elapsed,rows[-1]['progress'],flush=True)

    measure('graph-null', [*before[:limit], '-/filter_complex', graph.name, '-map', '[video]', '-map', '[audio]',
                           '-c:v', 'wrapped_avframe', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
                           '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2', '-t', str(case['video_duration']),
                           '-f', 'null', os.devnull])
    raw = work/'input.yuv'
    ffmpeg('-f','lavfi','-i','testsrc2=s=1280x720:r=30:d=5','-c:v','rawvideo','-pix_fmt','yuv420p','-threads','1',
           '-f','rawvideo','-n',raw)
    for i in range(5):
        for config in (configs if i%2==0 else configs[::-1]):
            encoder = CPU_ARGS if config=='A' else nvenc(config)
            measure('raw-'+config,[FFMPEG,'-hide_banner','-v','error','-nostdin','-f','rawvideo','-pixel_format','yuv420p',
                                    '-video_size','1280x720','-framerate','30','-i',raw,
                                    *encoder,'-pix_fmt','yuv420p','-f','null',os.devnull])
    save(LOGS/(label+'.json'),rows)


def failures(root, label):
    from dubbing import presentation_media
    from dubbing.pipeline import Cancelled

    work = root/label
    work.mkdir()
    fixture = short_fixture(root,'W2')
    original = presentation_media._run
    rows = []
    for cut in ('missing-encoder','option','unavailable-gpu','cancel','invalid-output'):
        published = work/(cut+'.mp4')
        attempts = []
        child = []
        child_dirs = []
        cancelled_frame = []

        def checkpoint():
            if cut=='cancel' and child and child[0].poll() is None:
                encoding=progress(child_dirs[0])
                frame=int(encoding.get('frame','0'))
                if frame>0 and encoding.get('progress')!='end':
                    cancelled_frame.append(frame)
                    raise Cancelled('Benchmark cancel')

        def execute(args,directory,length,stop,callback):
            args=list(args)
            index=args.index('-c:v')
            replacement = nvenc('p3-28')
            if cut=='missing-encoder':
                replacement=['-c:v','phase3a-encoder-missing']
            if cut=='option':
                replacement[replacement.index('-preset')+1]='p99'
            if cut=='unavailable-gpu':
                replacement += ['-gpu','999']
            args[index:index+len(CPU_ARGS)]=replacement
            if cut=='cancel':
                args[1:1]=['-stats_period','0.05']
                first_input=args.index('-i')
                args[first_input:first_input]=['-readrate','0.75']
            attempts.append(1)
            child_dirs.append(directory)

            def spawn(*values,**opts):
                process = subprocess.Popen(*values,**opts)
                child.append(process)
                return process

            interface=SimpleNamespace(Popen=spawn,DEVNULL=subprocess.DEVNULL,TimeoutExpired=subprocess.TimeoutExpired)
            with patch.object(presentation_media,'subprocess',interface):
                original(args,directory,length,stop,callback)
            if cut=='invalid-output':
                Path(args[-1]).write_bytes(b'fixture-invalid-output')

        try:
            with patch.object(presentation_media,'_run',execute):
                presentation_media.render_presentation(fixture.media,fixture.source,fixture.metadata,fixture.dubbed,published,
                    fixture.presentation,timeline=fixture.timeline,checkpoint=checkpoint)
        except (RuntimeError,ValueError,Cancelled) as error:
            assert len(attempts)==1 and len(child)==1 and child[0].returncode is not None
            assert not published.exists() and not list(work.glob('.presentation-*'))
            if cut=='cancel':
                assert isinstance(error,Cancelled) and cancelled_frame
            rows.append(dict(cut=cut,status='PASS',process_exit=child[0].returncode,
                             exception=type(error).__name__,detail=str(error)[-1200:],
                             cancelled_frame=cancelled_frame[0] if cancelled_frame else None))
        else:
            raise AssertionError(f'{cut}: failure unexpectedly published output')
    save(LOGS/(label+'.json'),rows)
    print(label,[r['cut'] for r in rows],flush=True)


def visual(label, quality_label):
    report = read(LOGS/(quality_label+'.json'))
    work=LOGS/label
    work.mkdir()
    centers=[(a+b)//2 for a,b in report['windows']]
    select="select='" + '+'.join(f'eq(n,{n})' for n in centers) + "'"
    sheets = []
    for row in report['rows']:
        if row['status']!='PASS':
            continue
        case=read(LOGS/(row['label']+'.json'))
        still=work/(row['label']+'-overview.png')
        crop=work/(row['label']+'-caption.png')
        ffmpeg('-i',case['output'],'-vf',select+',scale=280:-2,tile=3x1:padding=4:margin=2',
               '-frames:v','1','-threads','1','-n',still)
        ffmpeg('-i',case['output'],'-vf',select+",crop=iw:min(ih\\,320):0:ih-min(ih\\,320),tile=1x3:padding=4:margin=2",
               '-frames:v','1','-threads','1','-n',crop)
        sheets.append((still,crop))
    if len(sheets)==2:
        ffmpeg('-i',sheets[0][0],'-i',sheets[1][0],'-filter_complex','vstack','-frames:v','1',
               '-threads','1','-n',work/'overview.png')
        ffmpeg('-i',sheets[0][1],'-i',sheets[1][1],'-filter_complex','hstack','-frames:v','1',
               '-threads','1','-n',work/'captions.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scratch-dir', type=Path, required=True)
    parser.add_argument('--suite', choices=('d0', 'short', 'evaluate', 'isolate', 'failures', 'visual'), default='d0')
    parser.add_argument('--label', required=True)
    parser.add_argument('--configs', nargs='+', default=['A'])
    parser.add_argument('--reps', type=int, default=1)
    parser.add_argument('--first-sample', type=int, default=1)
    parser.add_argument('--workload', choices=('calibration','W0','W1','W2','W4-rotation','W4-landscape','W4-4k','W5'), default='W1')
    parser.add_argument('--suffix', choices=('.mp4','.mkv'), default='.mp4')
    parser.add_argument('--baseline-label')
    parser.add_argument('--candidate-labels', nargs='*', default=[])
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.label):
        parser.error('Unsafe run label.')
    for name in [args.baseline_label, *args.candidate_labels]:
        if name is not None and not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            parser.error('Unsafe evidence label.')
    if any(v not in ('A', 'copy') and not re.fullmatch(r'p[1-7]-[1-4]?[0-9]', v) for v in args.configs):
        parser.error('Invalid candidate configuration.')
    root = args.scratch_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    if args.suite=='evaluate':
        evaluate(root,args.label,args.baseline_label,args.candidate_labels)
        return
    if args.suite=='isolate':
        isolate(root,args.label,args.baseline_label,args.configs)
        return
    if args.suite=='failures':
        failures(root,args.label)
        return
    if args.suite=='visual':
        visual(args.label,args.baseline_label)
        return
    fixture = short_fixture(root, args.workload) if args.suite == 'short' else None
    for sample in range(args.first_sample, args.first_sample+args.reps):
        order = args.configs if sample % 2 else args.configs[::-1]
        for config in order:
            label = f'{args.label}-{sample}-{config}'
            if fixture:
                short_export(root, fixture, args.workload, label, config, suffix=args.suffix)
            else:
                d0_export(root, label, config)


if __name__ == '__main__':
    main()
