"""Measure real VieNeu ONNX/CPU on disposable projects with controlled and live shortening."""

import argparse
import array
import ctypes
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import wave
from ctypes import wintypes
from importlib import import_module
from pathlib import Path
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch


phase1b = import_module('benchmark-phase1b')
REPO = phase1b.REPO
SCRATCH = REPO / '.verification'
BASELINE = SCRATCH / 'phase1c-baseline-engine'
RUNTIME = REPO / '.dev'
VIENEU = RUNTIME / 'models/vieneu'
CANDIDATES = ('Xin mời tất cả quý vị bước vào bên trong căn phòng này ngay.', 'Xin mời vào phòng.')
ROWS = (
    dict(id='1', start=0., end=.6, text='Please come into this room right now.',
         translation='Xin mời tất cả quý vị bước vào bên trong căn phòng này ngay bây giờ.'),
    dict(id='2', start=2.6, end=8., text='I will close the door.', translation='Tôi sẽ đóng cửa.'),
)


class MemoryStatus(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in ('total', 'available', 'page_total', 'page_available',
                                                'virtual_total', 'virtual_available', 'extended')]


def ram_sample():
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return dict(ns=perf_counter_ns(), total=status.total, available=status.available)
    return None


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def wav_evidence(path):
    from dubbing.jobs import file_digest

    with wave.open(str(path), 'rb') as track:
        frames, rate, width = track.getnframes(), track.getframerate(), track.getsampwidth()
        channels = track.getnchannels()
        pcm = array.array('h', track.readframes(frames)) if width == 2 else []
    voiced = [index for index, sample in enumerate(pcm) if abs(sample) >= 128]
    return dict(path=str(path), sha256=file_digest(path), frames=frames, rate=rate, channels=channels, width=width,
                clipping=sum(abs(sample) >= 32767 for sample in pcm),
                leading_quiet_frames=voiced[0] if voiced else frames,
                trailing_quiet_frames=frames-1-voiced[-1] if voiced else frames)


def worker(args):
    utility = phase1b.baseline_tools(args.engine)
    from dubbing import perf_trace, providers
    from dubbing.jobs import digest
    from dubbing.pipeline import Engine, job_options

    root = args.root / args.label
    root.mkdir(exist_ok=False)
    settings = dict(tts_device='cpu', translation_device='gpu', tts_model_path=str(VIENEU),
                    ffmpeg_path=str(RUNTIME/'tools/ffmpeg/bin/ffmpeg.exe'),
                    ffprobe_path=str(RUNTIME/'tools/ffmpeg/bin/ffprobe.exe'), projects_dir=str(root/'projects'))
    pause = root/'pause'
    engine = Engine(root, settings, None, lambda _: None, pause_path=pause if args.case == 'resume' else None)
    source = root/'synthetic.mp4'
    source.write_bytes(b'Synthetic cue fixture; no video operations in this TTS benchmark.')
    rows = [dict(row) for row in ROWS]
    if args.case in ('single', 'resume'):
        rows[0]['end'] = 2.4
        rows[0]['translation'] = 'Mời bạn vào phòng.'
    if args.case == 'live-tight':
        rows[0]['end'] = .25
    if args.case == 'quality':
        rows[0].update(end=2.4, text='Doctor Lan will not send 27 batteries to Hanoi.',
                       translation='Bác sĩ Lan không gửi hai mươi bảy viên pin đến Hà Nội.')
        rows[1].update(text='The deposit is 85 dollars.', translation='Tiền đặt cọc là tám mươi lăm đô la.')
    automatic = args.case in ('overflow', 'live-tight')
    options = job_options(dict(source_language='en', auto_resolve_warnings=automatic, fit_speech_to_cues=automatic))
    if args.case == 'quality':
        options['voice'] = 'Hải Đăng'
    job = engine.jobs.create(source, options, settings=settings, new_project=True)
    job.update(segments=rows, metadata={'duration': 10.})
    engine.jobs.save(job)
    input_digest = digest(rows, options)
    raw, speech = providers.ollama_request, providers.VieNeuSpeech.synthesize
    speech_file = engine.speech_file
    response_queue = iter(CANDIDATES)
    events, reports, traces = [], [], []

    def observe_http(endpoint, payload=None, **kwargs):
        start = perf_counter_ns()
        if args.port:
            if endpoint in ('/api/chat', '/api/generate'):
                perf_trace.mark('benchmark.hymt.before_request')
            result = raw(endpoint, payload, **kwargs)
        elif endpoint == '/api/tags':
            result = {'models': [{'name': providers.OLLAMA_DEFAULT_MODEL, 'digest': phase1b.MODEL_DIGEST, 'size': 1}]}
        elif endpoint == '/api/chat':
            result = {'done': True, 'done_reason': 'stop', 'message': {'content': next(response_queue)}}
        else:
            raise AssertionError(f'Unexpected controlled request {endpoint}')
        if endpoint == '/api/chat':
            events.append(dict(event='shortening', ns=start, wall_ns=perf_counter_ns()-start,
                               payload=payload, response=result, ram=ram_sample()))
        return result

    def observe_speech(provider, text, voice, destination):
        state = raw('/api/ps').get('models') if args.port else None
        events.append(dict(event='infer_entry', ns=perf_counter_ns(), text=text, voice=voice,
                           resident=state, ram=ram_sample()))
        if not args.port:
            import numpy as np

            np.random.seed(20261206 + sum(row['event'] == 'infer_entry' for row in events))
        result = speech(provider, text, voice, destination)
        if args.case == 'resume' and not reports:
            pause.touch()
        return result

    def observe_file(*pos, **kwargs):
        output = speech_file(*pos, **kwargs)
        if output.parent.name.startswith('.timing-candidate-'):
            events.append(dict(event='trial', ns=perf_counter_ns(), audio=wav_evidence(output)))
        return output

    def measure(label, action):
        trace, gpu, ram, stop = perf_trace.Trace(), [], [], threading.Event()

        def collect_ram():
            while not stop.is_set():
                sample = ram_sample()
                if sample:
                    ram.append(sample)
                stop.wait(.5)

        samplers = [threading.Thread(target=utility.gpu_samples, args=(stop,gpu), daemon=True),
                    threading.Thread(target=collect_ram, daemon=True)]
        for sampler in samplers:
            sampler.start()
        before = len(events)
        started = perf_counter_ns()
        try:
            with perf_trace.capture(trace):
                action()
                perf_trace.sample_process_peak()
            ended = perf_counter_ns()
        finally:
            stop.set()
            for sampler in samplers:
                sampler.join()
        perf_trace.write(trace, root/f'{label}.trace.json')
        wavs = {row['id']: wav_evidence(Path(row['audio_path'])) for row in job['segments'] if row.get('audio_path')}
        summary = dict(label=label, wall_ns=ended-started, events=events[before:], gpu=gpu, ram=ram, wavs=wavs,
                       status=job['status'], valid=engine.voices_valid(job), pause_reason=job.get('pause_reason'),
                       alignment=bool(job.get('alignment_receipt')), warning_resolution=job.get('warning_resolution'),
                       cues=[{key: row.get(key) for key in ('id','voice_used','speech_override','speech_proposal','timing_quality')}
                             for row in job['segments']], trace=f'{label}.trace.json')
        reports.append(summary)
        traces.append(trace)
        save(root/'summary.json', dict(case=args.case, variant=args.variant, live=bool(args.port),
             lease=args.lease, input_digest=input_digest, settings=settings, options=options, passes=reports))
        print(root.name, label, summary['status'], f'{summary["wall_ns"]/1e9:.3f}s', flush=True)

    def run(fit=False):
        with engine.working(job):
            if fit:
                engine.resolve_warnings(job, {})
            else:
                engine.stage_synthesize(job)
                job['status'] = 'ready'

    with patch.object(providers, 'ollama_endpoint', return_value=('127.0.0.1', args.port)), \
         patch.object(providers, 'ollama_request', side_effect=observe_http), \
         patch.object(providers.VieNeuSpeech, 'synthesize', observe_speech), \
         patch.object(engine, 'speech_file', side_effect=observe_file):
        if args.port:
            if not phase1b.owner(args.port, args.pid):
                raise RuntimeError('Live fixture requires an isolated listener owned by the harness.')
            if args.lease == 'exclusive':
                engine._translation_process_guard = lambda: phase1b.owner(args.port, args.pid)
        if automatic:
            measure('overflow', lambda: run(fit=True))
            overflow = reports[0]
            if not args.port and (traces[0].counters.get('align.trial_wav_reused') != 1 or
                                  len([row for row in overflow['events'] if row['event'] == 'trial']) != 2 or
                                  not overflow['alignment']):
                raise RuntimeError('Controlled fixture must exercise one rejected and one accepted trial.')
            job = engine.jobs.load(job['id'])
            measure('reopen', run)
        elif args.case == 'resume':
            measure('pause', run)
            pause.unlink()
            job = engine.jobs.load(job['id'])
            measure('resume', run)
        elif args.case == 'quality':
            def swap_voice():
                with engine.working(job):
                    engine.stage_synthesize(job)
                    events.append(dict(event='selected', voice=job['options']['voice'],
                                       wavs=[wav_evidence(Path(row['audio_path'])) for row in job['segments']]))
                    job['options'].update(voice='Mai Anh', speed=1.1)
                    engine.stage_synthesize(job)
                    job['status'] = 'ready'

            measure('voice-switch', swap_voice)
        else:
            measure('cold', run)
            job = engine.jobs.load(job['id'])
            measure('warm', run)
            job['segments'][-1]['translation'] = 'Tôi sẽ khóa cửa.'
            measure('one-miss', run)


def campaign(args):
    utility = phase1b.baseline_tools(REPO/'engine')
    root = SCRATCH/'phase1c-vieneu'/args.label
    root.mkdir(parents=True, exist_ok=False)
    runner = utility.Runner(root, {})
    from dubbing import providers
    from dubbing.jobs import file_digest

    weights = [VIENEU/'onnx_update'/name for name in providers.TTS_ONNX_FILES]
    weights.extend((VIENEU/'denoiser.onnx', VIENEU/'voices_v3_turbo.json'))
    codec_root = VIENEU/'hub'/('models--' + providers.ONNX_CODEC_REPO.replace('/', '--'))
    codec_revision = (codec_root/'refs/main').read_text(encoding='utf-8').strip()
    weights.extend(codec_root/'snapshots'/codec_revision/name for name in providers.TTS_CODEC_FILES)
    asset = Path(importlib.metadata.distribution('vieneu').locate_file('vieneu/assets/voices_v3_turbo.json'))
    save(root/'identity.json', dict(python=sys.version, codec_revision=codec_revision,
         packages={name: importlib.metadata.version(name)
         for name in ('vieneu','onnxruntime','numpy','sea-g2p')}, ram=ram_sample(), weights={str(item):file_digest(item)
         for item in [*weights,asset] if item.is_file()}))

    def run(case, variant, label, port=None, pid=None, lease='shared'):
        env = utility.environment()
        env['AIVD_VIENEU_SESSION_REUSE'] = '1' if variant == 'B' else '0'
        command = [sys.executable,'-X','utf8','-B',__file__,'--worker','--root',str(root),'--case',case,
                   '--variant',variant,'--label',label,'--engine',str(BASELINE if variant == 'A' else REPO/'engine')]
        if port:
            command += ['--port',str(port),'--pid',str(pid),'--lease',lease]
        subprocess.run(command, cwd=REPO, env=env, check=True, timeout=900)

    if args.suite == 'warm-d0':
        return warm_d0(root, args.reference)
    if args.suite == 'quality':
        for variant in ('A','B'):
            run('quality',variant,f'quality-{variant}')
        return

    if args.suite == 'gate':
        run('overflow','A','overflow-1-A')
        run('single','A','single-1-A')
        return
    if args.suite == 'compare':
        for rep in range(1, 6):
            variants = ('A','B') if rep % 2 else ('B','A')
            for case in ('overflow','single'):
                for variant in (*variants, 'C') if rep == 1 else variants:
                    run(case,variant,f'{case}-{rep}-{variant}')
        for variant in ('A','B','C'):
            run('resume',variant,f'resume-1-{variant}')
        return

    def live(version, port, process):
        print(f'Ollama {version["version"]}, isolated port {port}', flush=True)
        cases = [('overflow','exclusive',('A','B')), ('overflow','shared',('B','A'))]
        if args.suite == 'live-compare':
            cases.append(('live-tight','shared',('A','B')))
        for case, lease, variants in cases:
            for variant in variants if args.suite == 'live-compare' else ('A',):
                if not phase1b.owner(port, process.pid):
                    raise RuntimeError('Private listener ownership changed.')
                if providers.ollama_request('/api/ps').get('models'):
                    providers.ollama_request('/api/generate', {'model': providers.OLLAMA_DEFAULT_MODEL,
                                                               'keep_alive':0,'stream':False})
                    deadline = monotonic() + 15
                    while providers.ollama_request('/api/ps').get('models'):
                        if monotonic() >= deadline:
                            raise RuntimeError('Private daemon model did not unload between benchmark cases.')
                        sleep(.2)
                label = f'live-{lease}-{variant}' if case == 'overflow' else f'live-tight-{lease}-{variant}'
                run(case,variant,label,port,process.pid,lease)

    utility.hy_mt_live(runner,RUNTIME,measure=live,model_store=SCRATCH/'phase1b-hy-mt/ollama-models')


def warm_d0(root, reference):
    from dubbing import perf_trace, providers
    from dubbing.jobs import file_digest, read_json
    from dubbing.pipeline import Engine

    source = reference.resolve(strict=True)
    if not source.is_relative_to(SCRATCH.resolve()):
        raise ValueError('D0 reference must be an existing scratch fixture.')
    manifest = source/'project.json'
    before = file_digest(manifest)
    original = read_json(manifest)
    copy = root/'fixture'
    copy.mkdir()
    shutil.copy2(manifest, copy/'project.json')
    shutil.copy2(source/'.dubbing-project', copy/'.dubbing-project')
    for cue in original['segments']:
        name = Path(cue['audio_path'])
        path = (source/name).resolve(strict=True)
        if not path.is_relative_to((source/'05-voice').resolve()) or name.is_absolute():
            raise ValueError('Selected WAV must belong to the D0 scratch fixture.')
        output = copy/name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, output)
    engine = Engine(root, {}, None, lambda _: None)
    job = engine.jobs.open_project(copy)
    job['settings']['projects_dir'] = str(root/'projects')
    job['options']['auto_resolve_warnings'] = False
    trace = perf_trace.Trace()
    with patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('D0 warm path requested synthesis')), \
            perf_trace.capture(trace):
        started = perf_counter_ns()
        with engine.working(job):
            if not engine.voices_valid(job):
                raise RuntimeError('D0 selected WAVs do not match their original synthesis identity.')
            engine.stage_synthesize(job)
            job['status'] = 'ready'
        elapsed = perf_counter_ns()-started
    perf_trace.write(trace, root/'warm-d0.trace.json')
    save(root/'summary.json', dict(wall_ns=elapsed, cues=len(job['segments']), device=job['settings'].get('tts_device') or 'auto',
         cached=trace.counters.get('tts.reused_selected_wav', 0), original_manifest_unchanged=file_digest(manifest)==before,
         model_init=trace.spans.get('tts.initialize', {}).get('count', 0),
         inference=trace.spans.get('tts.inference', {}).get('count', 0)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('gate','compare','live','live-compare','warm-d0','quality'), default='gate')
    parser.add_argument('--reference', type=Path, default=SCRATCH/'p0-d0-323mzijs'/'fixture')
    parser.add_argument('--label', required=True)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--case', choices=('overflow','single','resume','live-tight','quality'))
    parser.add_argument('--variant')
    parser.add_argument('--root', type=Path)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--port', type=int)
    parser.add_argument('--pid', type=int)
    parser.add_argument('--lease', default='shared')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.label):
        parser.error('Invalid scratch label.')
    worker(args) if args.worker else campaign(args)
