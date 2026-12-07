"""Benchmark the voice journal through real synthesize passes on scratch projects."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from collections import Counter
from contextlib import nullcontext
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
SCRATCH = REPO / '.verification'
BASELINE = SCRATCH / 'phase2a-instrumented-engine'
D0 = SCRATCH / 'p0-d0-323mzijs' / 'fixture'


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def wav(path, sample=512):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes((sample.to_bytes(2, 'little', signed=True) * 2 + b'\x00\x00\x00\x00') * 1200)


def copy_d0(engine, root):
    from dubbing.jobs import read_json

    folder = root / 'fixture'
    folder.mkdir()
    for name in ('project.json', '.dubbing-project'):
        shutil.copy2(D0 / name, folder / name)
    for row in read_json(D0 / 'project.json')['segments']:
        name = Path(row['audio_path'])
        source = (D0 / name).resolve(strict=True)
        if name.is_absolute() or not source.is_relative_to((D0 / '05-voice').resolve()):
            raise ValueError('D0 selected WAV escaped its scratch fixture.')
        destination = folder / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    job = engine.jobs.open_project(folder)
    job['settings']['projects_dir'] = str(root / 'projects')
    job['options']['auto_resolve_warnings'] = False
    return job


def make_synthetic(engine, root, cues, workload):
    from dubbing.manual_audio import select_manual_take
    from dubbing.pipeline import job_options
    from dubbing.spoken import SPOKEN_TEXT_VERSION, spoken_input

    source = root / 'synthetic.mp4'
    source.write_bytes(b'No video decoding is needed for this stage.')
    options = job_options({'source_language': 'vi', 'voice': 'Hải Đăng', 'auto_resolve_warnings': False})
    job = engine.jobs.create(source, options, new_project=True)
    job['metadata'] = {'duration': cues * 2.0}
    shared = engine.jobs.directory(job['id']) / '05-voice' / 'selected.wav'
    wav(shared)
    key = engine.tts_key()
    for index in range(cues):
        text = 'Mời bạn vào phòng.'
        row = dict(id=str(index), text=text, translation=text, start=index*2., end=index*2.+1.,
                   audio_path=str(shared), audio_manual=False, spoken_text=text, spoken_text_version=SPOKEN_TEXT_VERSION,
                   voice_used=options['voice'], warning=None)
        row['audio_key'] = engine.segment_audio_key(row, options, key)
        engine.measure_segment_audio(row)
        job['segments'].append(row)
    state = job['stages']['synthesize']
    state.update(status='ready', completed=cues, total=cues)
    row = job['segments'][cues//2]
    if workload == 'missing-receipt':
        row.pop('audio_measurement')
    elif workload == 'new-take':
        # Previous selected WAV and manual evidence are committed first. The
        # checkpoint then has to materialize a new project-owned shared hit.
        engine.speech_cache.mkdir(parents=True)
        cached = engine.speech_cache / ('tts-' + row['audio_key'] + '.wav')
        wav(cached)
        engine.record_audio_cache(cached, row['audio_key'])
        row.update(audio_path=None, audio_measurement=None, audio_duration_frames=None)
    elif workload == 'manual':
        row.update(source_manual=True, translation_manual=True)
        with patch('dubbing.manual_audio.time.time', return_value=1):
            select_manual_take(row, options, shared, spoken_input(row, options))
        engine.measure_segment_audio(row)
    elif workload in ('one-miss', 'tampered'):
        alternative = shared.with_name('separate.wav')
        wav(alternative)
        row['audio_path'] = str(alternative)
        engine.measure_segment_audio(row)
        if workload == 'one-miss':
            alternative.unlink()
        else:
            wav(alternative, sample=1224)
    engine.preflight_speech(job)
    engine.jobs.save(job)
    return job


def worker(args):
    import_module('benchmark-phase1b').baseline_tools(args.engine)
    from dubbing import perf_trace, providers
    from dubbing.jobs import VOICE_FIELDS, digest, read_json
    from dubbing.pipeline import Engine

    root = args.root / args.label
    root.mkdir(exist_ok=False)
    measurements, classification = [], []
    pauses = root / 'pause'
    pause_next = args.workload == 'resume'
    fake_calls = 0

    def send(event):
        nonlocal pause_next
        trace = perf_trace.current()
        if trace is not None:
            with perf_trace.span('cli.json_encode'):
                data = json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')
            perf_trace.count('cli.events.' + event['type'])
            perf_trace.count('cli.bytes.' + event['type'], len(data) + 2)
        if pause_next and event['type'] == 'progress' and event.get('stage') == 'synthesize':
            pause_next = False
            pauses.touch()

    settings = {'ffmpeg_path':str(REPO/'.dev/tools/ffmpeg/bin/ffmpeg.exe'),
                'ffprobe_path':str(REPO/'.dev/tools/ffmpeg/bin/ffprobe.exe'),
                'tts_model_path':str(REPO/'.dev/models/vieneu')}
    engine = Engine(root, settings, None, send, pause_path=pauses if pause_next else None)
    job = copy_d0(engine, root) if args.workload == 'd0' else make_synthetic(engine, root, args.cues, args.workload)
    directory = engine.jobs.directory(job['id'])
    manifest = directory/'project.json'
    baseline_rows = {}
    progress_covered = False
    seen_generated = seen_shared = 0

    class FakeSpeech:
        def __init__(self, *_):
            if args.workload not in ('one-miss', 'tampered'):
                raise AssertionError('Warm/checkpoint fixture entered synthesis.')

        def synthesize(self, text, voice, destination):
            nonlocal fake_calls
            fake_calls += 1
            perf_trace.count('benchmark.fake_tts_inference')
            wav(destination)

    append = engine.jobs.save_segment_progress
    synthesize = engine.stage_synthesize

    def classify(job, row):
        nonlocal progress_covered, seen_generated, seen_shared
        counters = perf_trace.current().counters
        generated = counters['benchmark.fake_tts_inference']
        shared = counters['tts.reused_shared_wav']
        previous = baseline_rows.get(row['id'])
        fields = {key:row[key] for key in VOICE_FIELDS if key in row}
        different = set(fields) | set(previous or {})
        different = {key for key in different if (key in fields) != (key in (previous or {}))
                     or fields.get(key) != (previous or {}).get(key)}
        causes = []
        if generated > seen_generated:
            causes.append('A')
        if shared > seen_shared:
            causes.append('B')
        seen_generated, seen_shared = generated, shared
        if previous is None:
            causes.append('J')
        if different & {'audio_path', 'audio_key', 'voice_used'}:
            causes.append('E')
        if different & {'audio_measurement', 'audio_duration_frames', 'audio_measurement_error'}:
            causes.append('D')
        if different & {'spoken_text', 'spoken_text_version', 'speech_quality', 'warning'}:
            causes.append('C')
        if different & {'audio_manual', 'manual_take_revision', 'manual_take_pending', 'manual_takes', 'voice_gender',
                        'voice_gender_key', 'voice_gender_confidence', 'voice_gender_override'}:
            causes.append('F')
        if not causes:
            causes.append('I' if progress_covered else 'H')
        else:
            progress_covered = False
        classification.append(dict(ordinal=len(classification)+1, causes=causes, fields=sorted(different)))
        return append(job, row)

    def stage(job):
        nonlocal progress_covered, baseline_rows
        saved = engine.jobs._paths(read_json(manifest), directory, False) if args.classify else None
        if saved:
            progress = saved['stages']['synthesize']
            progress_covered = progress.get('completed') == progress.get('total') == len(job['segments'])
            baseline_rows = {row['id']:{key:row[key] for key in VOICE_FIELDS if key in row} for row in saved['segments']}
        return synthesize(job)

    def measure(label, action):
        trace = perf_trace.Trace()
        start = perf_counter_ns()
        with perf_trace.capture(trace):
            action()
            perf_trace.sample_process_peak()
        count = trace.counters
        measurements.append(dict(label=label, wall_ns=perf_counter_ns()-start, trace=trace.document(),
                                 status=job['status'], fake_calls=fake_calls))
        print(root.name, label, round(measurements[-1]['wall_ns']/1e9,3),
              count['store.voice_journal_committed'], count['store.voice_journal_noop'], flush=True)

    def run():
        with engine.working(job, timed=True):
            stage(job)
            job['status'] = 'ready'

    append_hook = patch.object(engine.jobs, 'save_segment_progress', side_effect=classify) if args.classify else nullcontext()
    with patch.object(providers, 'VieNeuSpeech', FakeSpeech), append_hook:
        measure('synthesize', run)
        if args.workload == 'resume':
            assert job['status']=='paused'
            pauses.unlink()
            job = engine.jobs.load(job['id'])
            measure('resume', run)
        if args.rollback_after:
            job = engine.jobs.load(job['id'])
            os.environ['AIVD_VOICE_JOURNAL_NOOP_SKIP'] = '0'
            measure('rollback', run)
        measure('reopen', lambda: engine.jobs.load(job['id']))
        if args.workload == 'replay':
            # A committed write before the request's next full manifest save.
            row = job['segments'][1]
            row['warning'] = 'Pending snapshot consolidation.'
            engine.jobs.save_segment_progress(job, row)
            journal = directory/'05-voice/segment-progress.jsonl'
            before = manifest.read_bytes(), journal.read_bytes()

            def replay():
                loaded = engine.jobs.load(job['id'])
                assert loaded['segments'][1]['warning'] == row['warning']

            measure('replay', replay)
            assert (manifest.read_bytes(), journal.read_bytes()) == before
            job = engine.jobs.load(job['id'])
            measure('materialize', lambda: engine.jobs.save(job))
            assert not journal.exists()
    reopened = engine.jobs.load(job['id'])
    saved = engine.jobs._paths(reopened, directory, True)
    # Compare durable WAV contents and metadata independent of workspace path.
    output = []
    for row in saved['segments']:
        voice = {key:row[key] for key in VOICE_FIELDS if key in row}
        path = voice.pop('audio_path', None)
        sample_hash = hashlib.sha256((directory/path).read_bytes()).hexdigest() if path else None
        output.append((row['id'], voice, sample_hash))
    write(root/'summary.json', dict(workload=args.workload, variant=args.variant, cue_count=len(output),
          classified=dict(Counter('/'.join(row['causes']) for row in classification)), append_classes=classification,
          runs=measurements, output_contract=digest(output), progress=saved['stages']['synthesize']))


def campaign(args):
    root = SCRATCH/'phase2a-voice-journal'/args.label
    root.mkdir(parents=True, exist_ok=False)

    def run(workload, cues, variant, sample, *, rollback_after=False):
        env = dict(os.environ, AIVD_VOICE_JOURNAL_NOOP_SKIP='1' if variant == 'B' else '0')
        for name in ('AIVD_DEV_MODE', 'AIVD_DEV_ROOT', 'AIVD_PERF_TRACE'):
            env.pop(name, None)
        engine = BASELINE if variant == 'A' else REPO/'engine'
        command = [sys.executable, '-X','utf8','-B',__file__,'--worker','--label',f'{workload}-{cues}-{sample}-{variant}',
                   '--root',str(root),'--engine',str(engine),'--workload',workload,'--cues',str(cues),'--variant',variant]
        if args.suite=='gate':
            command.append('--classify')
        if rollback_after:
            command.append('--rollback-after')
        subprocess.run(command, cwd=REPO, env=env, check=True, timeout=900)

    if args.suite == 'gate':
        for workload, cues in (('d0',128), ('warm',128), ('one-miss',12), ('missing-receipt',12),
                               ('new-take',12), ('tampered',12), ('manual',12), ('resume',12)):
            run(workload, cues, 'A', 1)
        return
    if args.suite == 'scale':
        for sample in range(args.first_sample, args.first_sample+args.reps):
            for variant in ('A','B') if sample % 2 else ('B','A'):
                run('warm',args.cues,variant,sample)
        return
    for sample in range(1,6):
        for variant in ('A','B') if sample % 2 else ('B','A'):
            if args.suite == 'compare':
                run('d0',128,variant,sample,rollback_after=variant=='B' and sample==1)
            run('warm',128,variant,sample)
    for workload in ('one-miss','missing-receipt','new-take','tampered','manual','resume'):
        for sample in range(1, 6 if args.suite == 'synthetics' else 2):
            for variant in ('A','B') if sample % 2 else ('B','A'):
                run(workload,12,variant,sample)
        run(workload,12,'C',1)
    if args.suite == 'synthetics':
        for variant in ('A', 'B', 'C'):
            run('replay', 12, variant, 1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('gate','compare','synthetics','scale'), default='gate')
    parser.add_argument('--label', required=True)
    parser.add_argument('--cues', type=int, default=128)
    parser.add_argument('--reps', type=int, default=3)
    parser.add_argument('--first-sample', type=int, default=1)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--workload')
    parser.add_argument('--variant')
    parser.add_argument('--classify', action='store_true')
    parser.add_argument('--rollback-after', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.label):
        parser.error('Invalid scratch label.')
    worker(args) if args.worker else campaign(args)
