"""Sequential, process-isolated Whisper Phase 1A benchmark using synthetic D1 media."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]


def sample_gpu(stop, samples, first):
    try:
        while not stop.is_set():
            result = subprocess.run(['nvidia-smi', '--query-gpu=index,memory.used,utilization.gpu',
                                     '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=3,
                                    check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            for line in result.stdout.splitlines():
                gpu, used, utilization = map(int, line.split(','))
                samples.append(dict(ns=perf_counter_ns(), gpu=gpu, used_mib=used, utilization_pct=utilization))
            first.set()
            stop.wait(.6)
    except (OSError, ValueError, subprocess.SubprocessError):
        first.set()


def worker(args):
    sys.path.insert(0, str(args.engine))
    from dubbing import perf_trace, providers
    from dubbing.jobs import file_digest, read_json, write_json
    from dubbing.pipeline import Engine, Paused

    root = args.scratch
    run = args.run
    run.mkdir(parents=True)
    media = REPO / '.dev' / 'tools' / 'ffmpeg' / 'bin'
    settings = dict(ffmpeg_path=str(media / 'ffmpeg.exe'), ffprobe_path=str(media / 'ffprobe.exe'),
                    projects_dir=str(run / 'projects'), asr_device=args.device)
    pause = run / 'pause'
    stage_calls = 0

    def send(event):
        nonlocal stage_calls
        if event['type'] == 'progress' and event['stage'] == 'transcribe':
            stage_calls += 1
            if args.case == 'resume' and stage_calls == 1:
                pause.touch()

    engine = Engine(root, settings, None, send, pause_path=pause if args.case == 'resume' else None)
    engine.transcript_cache = run / 'transcript-cache'
    source = args.media or root / 'synthetic-5min.mp4'
    if not source.resolve().is_relative_to(root):
        raise ValueError('Benchmark media must belong to scratch.')
    project = engine.dispatch(dict(action='create_project', source=str(source),
                                   options=dict(source_language=args.language, auto_resolve_warnings=True),
                                   prepare_subtitles=False, new_project=True))
    identity = project['id']
    engine.dispatch(dict(action='run', job_id=identity, stop_after='extract'))
    job = engine.jobs.load(identity)
    source_audio = job['artifacts']['source_audio']
    case = args.case
    if case in ('repair', 'fallback'):
        job['segments'] = [dict(id=str(index), start=max(0., offset-.2), end=offset+3.7,
                                text='Mẫu nhận dạng cần rà soát.', asr_warning='Benchmark tiếng Việt')
                           for index, offset in enumerate((0., 30., 60.), 1)]
        engine.jobs.save(job)

    def mark_two_repairs(job, **kwargs):
        real_transcribe(job, **kwargs)
        eligible = [row for row in job['segments'] if 0 < row['end'] - row['start'] < 10]
        if len(eligible) < 2:
            raise ValueError('Combined benchmark requires two distinct short ASR cues.')
        for row in (eligible[0], eligible[-1]):
            row['asr_warning'] = 'Benchmark: deliberately request an independent repair window.'

    def translation_boundary(*args, **kwargs):
        perf_trace.mark('benchmark.translation_boundary')
        raise Paused('Benchmark stops before translation inference.')

    def repair_only():
        from dubbing.warning_resolution import collect_warning_issues

        current = engine.jobs.load(identity)
        with engine.working(current):
            engine._begin_warning_resolution(current, explicit=True)
            engine._repair_warning_source(current, collect_warning_issues(current))
            current['status'] = 'ready'
        return current

    def measure(label, callback):
        trace = perf_trace.Trace()
        first, stop, samples = threading.Event(), threading.Event(), []
        sampler = threading.Thread(target=sample_gpu, args=(stop, samples, first), daemon=True)
        sampler.start()
        try:
            first.wait(4)
            with perf_trace.capture(trace):
                started = perf_counter_ns()
                perf_trace.mark('benchmark.request_start')
                result = callback()
                ended = perf_counter_ns()
                perf_trace.mark('benchmark.request_end')
                perf_trace.sample_process_peak()
            stop.wait(1.3)
        finally:
            stop.set()
            sampler.join()
        perf_trace.write(trace, run / f'{label}.trace.json')
        runs.append(dict(label=label, status=result['status'], wall_ns=ended-started, gpu_samples=samples,
                         trace=f'{label}.trace.json'))
        return result

    request = dict(action='run', job_id=identity, stop_after='transcribe')
    real_transcribe = engine.stage_transcribe
    runs = []
    if case == 'combined':
        with patch.object(engine, 'stage_transcribe', side_effect=mark_two_repairs), \
             patch.object(engine, 'stage_translate', side_effect=translation_boundary):
            measure('combined', lambda: engine.dispatch(dict(request, stop_after='translate')))
    elif case in ('repair', 'fallback'):
        if case == 'fallback':
            with patch.object(providers, 'whisper_cuda', return_value=(0, 'Controlled CUDA availability fixture.')):
                measure('fallback', repair_only)
        else:
            measure('repair', repair_only)
            same = engine.jobs.load(identity)
            same['segments'] = job['segments']
            engine.jobs.save(same)
            measure('repair-receipt-cache', repair_only)
    elif case == 'resume':
        paused = measure('pause-after-one', lambda: engine.dispatch(request))
        if paused['status'] != 'paused':
            raise ValueError('Expected a paused checkpoint.')
        pause.unlink()
        measure('resume', lambda: engine.dispatch(request))
        measure('reopen-cache', lambda: Engine(root, settings, None, send).dispatch(request))
    else:
        measure('asr', lambda: engine.dispatch(request))
        measure('reopen-cache', lambda: Engine(root, settings, None, send).dispatch(request))

    saved = engine.jobs.load(identity)
    folder = engine.jobs.directory(identity) / '03-transcript'
    windows = sorted([read_json(path) for path in folder.glob('source-repair-*.json')], key=lambda row: row['window'])
    result = dict(case=case, source_sha256=file_digest(source), audio_sha256=file_digest(Path(source_audio)),
                  model_sha256=file_digest(providers.whisper_model_path(settings, root) / 'model.bin'),
                  segments=[{key: row.get(key) for key in ('id', 'text', 'start', 'end', 'asr_warning')} for row in saved['segments']],
                  windows=[dict(window=row['window'], recognized=row['recognized']) for row in windows], runs=runs)
    write_json(run / 'summary.json', result)
    print(run / 'summary.json', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', type=Path, default=REPO / 'engine')
    parser.add_argument('--scratch', type=Path, default=REPO / '.verification' / 'phase1a-whisper')
    parser.add_argument('--fixture', type=Path, default=REPO / '.verification' / 'p0-d1-3xcgimib')
    parser.add_argument('--media', type=Path, help='Optional media to copy into scratch for ASR or combined cases')
    parser.add_argument('--language', default='vi')
    parser.add_argument('--label', default='optimized')
    parser.add_argument('--cases', nargs='+', choices=('repair', 'asr', 'combined', 'resume', 'fallback'),
                        default=('repair', 'asr', 'combined', 'resume'))
    parser.add_argument('--repetitions', type=int, default=1)
    parser.add_argument('--device', choices=('cpu', 'gpu', 'auto'), default='gpu')
    parser.add_argument('--rollback', action='store_true')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--run', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--case', help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.engine, args.scratch, args.fixture = (item.resolve() for item in (args.engine, args.scratch, args.fixture))
    workspace = (REPO / '.verification').resolve()
    if not args.scratch.is_relative_to(workspace) or args.scratch == workspace:
        parser.error('--scratch must be under .verification')
    if not args.label.replace('-', '').replace('_', '').isalnum() or args.repetitions < 1:
        parser.error('Invalid label or repetition count')
    if args.worker:
        worker(args)
        return
    args.scratch.mkdir(parents=True, exist_ok=True)
    runtime = REPO / '.dev'
    for relative in ('models/whisper', 'runtime/whisper-cuda'):
        destination = args.scratch / relative
        if not destination.exists():
            shutil.copytree(runtime / relative, destination)
    media_args = []
    if args.media is not None:
        if any(case not in ('asr', 'combined') for case in args.cases):
            parser.error('--media requires asr or combined cases')
        source = args.media.resolve(strict=True)
        from hashlib import file_digest
        with source.open('rb') as stream:
            digest = file_digest(stream, 'sha256').hexdigest()
        copied = args.scratch / f'input-{digest}{source.suffix}'
        if not copied.exists():
            shutil.copy2(source, copied)
        media_args.extend(('--media', str(copied)))
    elif not (args.scratch / 'synthetic-5min.mp4').exists():
        shutil.copy2(args.fixture / 'synthetic-5min.mp4', args.scratch / 'synthetic-5min.mp4')
    env = dict(os.environ)
    for name in ('AIVD_DEV_MODE', 'AIVD_DEV_ROOT', 'AIVD_PERF_TRACE', 'AIVD_WHISPER_SESSION_REUSE'):
        env.pop(name, None)
    if args.rollback:
        env['AIVD_WHISPER_SESSION_REUSE'] = '0'
    for case in args.cases:
        for index in range(1, args.repetitions+1):
            run = args.scratch / 'runs' / f'{args.label}-{case}-{index}'
            if run.exists():
                raise FileExistsError(f'Run already exists: {run}')
            device = 'auto' if case == 'fallback' else args.device
            subprocess.run([sys.executable, '-X', 'utf8', '-B', __file__, '--worker', '--engine', str(args.engine),
                            '--scratch', str(args.scratch), '--run', str(run), '--case', case, '--device', device,
                            '--language', args.language, *media_args],
                           env=env, cwd=REPO, check=True, timeout=1200)


if __name__ == '__main__':
    main()
