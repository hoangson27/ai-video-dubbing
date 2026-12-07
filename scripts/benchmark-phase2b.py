"""Profile and compare Phase 2B on isolated projects with production stages."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import wave
from collections import Counter
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch


voice_fixture = import_module('benchmark-phase2a')
REPO, SCRATCH = voice_fixture.REPO, voice_fixture.SCRATCH
BASELINE = SCRATCH / 'phase2b-baseline-engine'


def profiling(stack, engine, observations):
    from dubbing import alignment, perf_trace, speech_edits, speech_timing, text_workflow, timing_workflow
    from dubbing import jobs

    seen = {}
    planner = speech_timing.build_plan
    measure = speech_timing.measure_audio
    view = timing_workflow.project_timing_view
    warning_round = 0
    audio = Counter()
    assessments_seen = {}
    observations['measurement'] = audio
    observations['speech_assessment'] = Counter()

    def plan(rows, duration, measurements, *, options=None, fit_speech_to_cues=False):
        nonlocal warning_round
        if perf_trace.current() is None:
            return planner(rows, duration, measurements, options=options, fit_speech_to_cues=fit_speech_to_cues)
        frame = sys._getframe(1)
        callsite = frame.f_code.co_name
        if callsite == 'assess_project_timing':
            while frame and frame.f_code.co_name not in ('view', '_summary', 'collect_warning_issues'):
                frame = frame.f_back
            if frame:
                callsite = frame.f_code.co_name
        if callsite == '_fit_warning_speech':
            warning_round += 1
        with perf_trace.span('profile.plan_identity'):
            settings = options or {}
            deps = (speech_timing.TIMING_VERSION, duration, [speech_timing._speech_identity(r) for r in rows],
                    [measurements.get(r['id']) for r in rows],
                    {k: settings[k] for k in ('voice', 'voice_mode', 'male_voice', 'female_voice', 'speed',
                                              'pronunciations', 'text_profile', 'target_language') if k in settings},
                    bool(fit_speech_to_cues or settings.get('fit_speech_to_cues')),
                    bool(settings.get('auto_resolve_warnings')))
            key = speech_timing._key(*deps)
        start = perf_counter_ns()
        result = planner(rows, duration, measurements, options=options, fit_speech_to_cues=fit_speech_to_cues)
        elapsed = perf_counter_ns() - start
        output = speech_timing._key(result)
        category = 'C' if callsite in ('align', 'align_speech', '_fit_warning_speech') else 'A'
        if key in seen:
            if seen[key] != output:
                raise AssertionError('Identical planner inputs yielded different outputs.')
            if category != 'C':
                category = 'B'
        seen[key] = output
        observations['planner'].append(dict(site=callsite, category=category, key=key, output=output, cues=len(rows),
                                            duration=duration, revision=(engine.job or {}).get('revision'),
                                            candidate_ordinal=warning_round, elapsed_ns=elapsed))
        return result

    def measurement(path, audio_key=None):
        trace = perf_trace.current()
        if trace is None:
            return measure(path, audio_key)
        counters = trace.counters
        hits, misses = counters['audio.measurement_hit'], counters['audio.measurement_miss']
        start = perf_counter_ns()
        try:
            return measure(path, audio_key)
        finally:
            outcome = ('hit' if counters['audio.measurement_hit'] != hits else
                       'scan_attempt' if counters['audio.measurement_miss'] != misses else 'stat_error')
            site = sys._getframe(1).f_code.co_name
            audio[site + '.' + outcome + '.count'] += 1
            audio[site + '.' + outcome + '.ns'] += perf_counter_ns() - start

    def timing_view(job):
        with perf_trace.span('profile.view_timing_projection'):
            return view(job)

    from dubbing import speech_quality
    assessment = speech_quality.assess_text

    def assess(row, options, *, check_normalizer=False, use_manual_take=True):
        if perf_trace.current() is None:
            return assessment(row, options, check_normalizer=check_normalizer, use_manual_take=use_manual_take)
        counts = observations['speech_assessment']
        site = sys._getframe(1).f_code.co_name
        is_view = site == '<listcomp>' and sys._getframe(2).f_code.co_name == 'assess_rows'
        reusable = is_view and not (check_normalizer or row.get('audio_manual') or row.get('manual_take_pending')
                                    or row.get('speech_override') is not None)
        key = None
        if reusable:
            with perf_trace.span('profile.speech_identity'):
                previous = row.get('speech_quality') or {}
                key = speech_timing._key(
                    {k: row.get(k) for k in ('text', 'translation', 'start', 'end', 'translation_stale',
                                             'translation_needs_review', 'asr_metadata', 'asr_warning',
                                             'source_boundary_warning', 'translation_generation_issue', 'translation_error')},
                    {k: previous.get(k) for k in ('normalizer_key', 'normalizer_checked', 'blockers', 'dropped_spans')},
                    {k: options.get(k) for k in ('source_language', 'target_language', 'pronunciations', 'text_profile')},
                    providers_version())
        start = perf_counter_ns()
        result = assessment(row, options, check_normalizer=check_normalizer, use_manual_take=use_manual_take)
        elapsed = perf_counter_ns() - start
        if is_view:
            outcome = 'outside'
            if key is not None and not any(item['code'] == 'language_uncertain' for item in result['warnings']):
                identity = speech_timing._key(result)
                outcome = 'repeat' if key in assessments_seen else 'changed'
                assert assessments_seen.setdefault(key, identity) == identity
            counts[outcome + '.count'] += 1
            counts[outcome + '.ns'] += elapsed
        return result

    from dubbing.providers import vieneu_normalizer_version as providers_version
    stack.enter_context(patch.object(speech_quality, 'assess_text', assess))

    def timed_call(module, name, metric):
        stack.enter_context(patch.object(module, name, perf_trace.timed(metric)(getattr(module, name))))

    def direct_view_call(function, metric):
        measured = perf_trace.timed(metric)(function)

        def call(*args, **kwargs):
            if sys._getframe(1).f_code.co_name == 'view':
                return measured(*args, **kwargs)
            return function(*args, **kwargs)

        return call

    for module in (speech_timing, alignment):
        stack.enter_context(patch.object(module, 'build_plan', plan))
        stack.enter_context(patch.object(module, 'measure_audio', measurement))
    stack.enter_context(patch.object(timing_workflow, 'project_timing_view', timing_view))
    timed_call(text_workflow, 'assess_rows', 'profile.view_speech_checks')
    timed_call(speech_edits, 'refresh_speech_edits', 'profile.speech_edits')
    timed_call(jobs, 'review_count', 'profile.view_review_count')
    stack.enter_context(patch.object(jobs.Jobs, 'directory',
                                     direct_view_call(jobs.Jobs.directory, 'profile.view_directory')))
    stack.enter_context(patch.object(jobs, 'copy', SimpleNamespace(
        deepcopy=direct_view_call(jobs.copy.deepcopy, 'profile.view_deepcopy'))))
    for method, metric in (('is_file', 'profile.view_artifact_exists'), ('resolve', 'profile.view_path_resolve'),
                           ('open', 'profile.view_log_open')):
        stack.enter_context(patch.object(Path, method, direct_view_call(getattr(Path, method), metric)))
    timed_call(jobs, 'normalize_presentation', 'profile.view_presentation')
    from dubbing import text_profile
    timed_call(text_profile, 'profile_windows', 'profile.view_profile_windows')


def worker(args):
    import_module('benchmark-phase1b').baseline_tools(args.engine)
    from dubbing import perf_trace, providers
    from dubbing.jobs import exclusive
    from dubbing.pipeline import Engine
    from dubbing.speech_timing import _MEASUREMENT_CACHE

    root = args.root / args.label
    root.mkdir(exist_ok=False)
    pause = root / 'pause'
    pause_pending = args.workload == 'resume'
    current_view = None
    event_digest = hashlib.sha256()

    def send(event):
        nonlocal pause_pending, current_view
        with perf_trace.span('cli.json_encode'):
            data = json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')
        perf_trace.count('cli.events.' + event['type'])
        perf_trace.count('cli.bytes.' + event['type'], len(data) + 2)
        if event['type'] == 'project':
            current_view = event['data']
        if event['type'] == 'progress':
            event_digest.update(data)
            if pause_pending and event.get('stage') == 'synthesize':
                pause_pending = False
                pause.touch()

    settings = {'ffmpeg_path': str(REPO/'.dev/tools/ffmpeg/bin/ffmpeg.exe'),
                'ffprobe_path': str(REPO/'.dev/tools/ffmpeg/bin/ffprobe.exe'),
                'tts_model_path': str(REPO/'.dev/models/vieneu')}
    engine = Engine(root, settings, None, send, pause_path=pause if pause_pending else None)
    job = (voice_fixture.copy_d0(engine, root) if args.workload == 'd0'
           else voice_fixture.make_synthetic(engine, root, args.cues, args.workload))
    if args.workload == 'multi-miss':
        for index in (args.cues//3, args.cues//2, args.cues-1):
            job['segments'][index].update(audio_path=None, translation=f'Mời bạn vào phòng số {index}.')
        engine.jobs.save(job)
    elif args.workload == 'timing-edit':
        job['segments'][args.cues//2]['end'] += .125
        engine.jobs.save(job)
    elif args.workload == 'elastic':
        row = job['segments'][1]
        row['end'] = row['start'] + .35
        longer = Path(row['audio_path']).with_name('overflow.wav')
        with wave.open(str(longer), 'wb') as wav:
            wav.setparams((1, 2, 48_000, 0, 'NONE', 'not compressed'))
            wav.writeframes((b'\x00\x02\x00\x00') * 46_080)
        row['audio_path'] = str(longer)
        engine.measure_segment_audio(row)
        job['options']['elastic_timing'] = True
        engine.jobs.save(job)
    _MEASUREMENT_CACHE.clear()
    observations = {'planner': []}
    runs = []

    class FixtureSpeech:
        def __init__(self, *_):
            if args.workload not in ('one-miss', 'multi-miss'):
                raise AssertionError('Unexpected inference.')

        def synthesize(self, text, voice, destination):
            perf_trace.count('benchmark.fixture_inference')
            voice_fixture.wav(destination)

    def run(label):
        nonlocal event_digest
        event_digest = hashlib.sha256()
        trace = perf_trace.Trace()
        start = perf_counter_ns()
        with exclusive(root), perf_trace.capture(trace), engine.working(job, timed=True):
            engine.stage_synthesize(job)
            if args.workload == 'elastic':
                engine.align_speech(job, elastic=True)
            job['status'] = 'ready'
        with perf_trace.capture(trace):
            perf_trace.sample_process_peak()
        wall_ns = perf_counter_ns()-start
        context = current_view or {}
        parity = []
        for row in context.get('segments', []):
            path = Path(row['audio_path'])
            speech_quality = dict(row.get('speech_quality') or {})
            if (row.get('speech_override') or {}).get('receipt'):
                speech_quality.pop('key', None)  # D0's assessment hash includes the relocation path.
            parity.append((row['id'], row.get('timing_quality'), row.get('audio_key'), row.get('audio_measurement'),
                           speech_quality, hashlib.sha256(path.read_bytes()).hexdigest()))
        from dubbing.jobs import digest
        aligned = job.get('alignment_receipt') or {}
        if args.workload == 'elastic':
            assert aligned['report']['elastic_spans'] and engine.alignment_current(job, verify_files=True)
        runs.append(dict(label=label, wall_ns=wall_ns, trace=trace.document(),
                         progress_digest=event_digest.hexdigest(), status=job['status'],
                         contract=digest(parity, context.get('timing_quality_summary'), context.get('review_count'),
                                         context.get('stages', {}).get('synthesize'), aligned.get('report'),
                                         aligned.get('dubbed_measurement'))))

    with ExitStack() as stack:
        stack.enter_context(patch.object(providers, 'VieNeuSpeech', FixtureSpeech))
        from dubbing import text_workflow
        stack.enter_context(patch.object(text_workflow, 'assess_rows',
                            perf_trace.timed('view.speech_projection')(text_workflow.assess_rows)))
        if args.profile:
            profiling(stack, engine, observations)
        run('request')
        if args.workload == 'resume' or args.rollback_after:
            if args.workload == 'resume':
                assert job['status'] == 'paused'
                pause.unlink()
            else:
                os.environ['AIVD_ALIGNMENT_PLAN_REUSE'] = '0'
                os.environ['AIVD_PROJECT_SPEECH_VIEW_REUSE'] = '0'
            job = engine.jobs.load(job['id'])
            run('resume' if args.workload == 'resume' else 'rollback')

    voice_fixture.write(root/'summary.json', dict(workload=args.workload, cues=len(job['segments']), runs=runs,
                         contract=runs[-1]['contract'], observations=observations))
    print(root.name, [round(run['wall_ns']/1e9, 3) for run in runs], flush=True)


def overflow(args):
    from types import SimpleNamespace
    trial = import_module('benchmark-phase1c')
    import_module('benchmark-phase1b').baseline_tools(args.engine)
    from dubbing.pipeline import Engine

    observations = {'planner': []}
    if args.profile:
        original = Engine.__init__

        def initialize(engine, *values, **options):
            original(engine, *values, **options)
            profiling(stack, engine, observations)

    with ExitStack() as stack:
        if args.profile:
            stack.enter_context(patch.object(Engine, '__init__', initialize))
        trial.worker(SimpleNamespace(engine=args.engine, root=args.root, label=args.label,
                                     case='overflow', variant=args.variant, port=None, pid=None, lease='shared'))
    if args.profile:
        voice_fixture.write(args.root/args.label/'profile.json', observations)


def campaign(args):
    root = SCRATCH/'phase2b'/args.label
    root.mkdir(parents=True, exist_ok=False)

    def run(workload, size, sample, variant='A', *, journal='1', rollback=False):
        env = dict(os.environ, AIVD_VOICE_JOURNAL_NOOP_SKIP=journal,
                   AIVD_ALIGNMENT_PLAN_REUSE='1' if variant in ('B', 'P') else '0',
                   AIVD_PROJECT_SPEECH_VIEW_REUSE='1' if variant in ('B', 'S') else '0', AIVD_VIENEU_SESSION_REUSE='1')
        for name in ('AIVD_DEV_MODE', 'AIVD_DEV_ROOT', 'AIVD_PERF_TRACE'):
            env.pop(name, None)
        engine = BASELINE if variant == 'A' else REPO/'engine'
        command = [sys.executable, '-X', 'utf8', '-B', __file__, '--worker', '--engine', str(engine),
                   '--root', str(root), '--label', f'{workload}-{size}-{sample}-{variant}', '--workload', workload,
                   '--cues', str(size), '--variant', variant]
        if args.suite == 'gate':
            command.append('--profile')
        if rollback:
            command.append('--rollback-after')
        subprocess.run(command, cwd=REPO, env=env, timeout=900, check=True)

    if args.suite == 'gate':
        for workload, size in (('d0', 128), ('warm', 128), ('warm', 1300)):
            run(workload, size, 1)
        run('overflow', 2, 1)
    elif args.suite == 'overflow':
        for sample in range(1, 6):
            for variant in ('A', 'B') if sample % 2 else ('B', 'A'):
                run('overflow', 2, sample, variant)
        run('overflow', 2, 1, 'C')
    elif args.suite == 'independent':
        for variant in ('P', 'S'):
            run('warm', 1300, 1, variant)
    else:
        if args.suite in ('compare', 'scale'):
            for sample in range(1, (3 if args.suite == 'scale' else 5) + 1):
                for variant in ('A', 'B') if sample % 2 else ('B', 'A'):
                    if args.suite == 'scale':
                        run('warm', 1300, sample, variant)
                    else:
                        run('d0', 128, sample, variant, rollback=(sample == 1 and variant == 'B'))
                        run('warm', 128, sample, variant)
        if args.suite == 'short':
            for workload in ('one-miss', 'multi-miss', 'timing-edit', 'resume', 'elastic'):
                size = 3 if workload == 'elastic' else 12
                for sample in range(1, 6):
                    for variant in ('A', 'B') if sample % 2 else ('B', 'A'):
                        run(workload, size, sample, variant)
                run(workload, size, 1, 'C')
            for variant in ('A', 'B', 'C'):
                run('warm', 128, 'journal-off', variant, journal='0')
            run('d0', 128, 'fresh', 'C')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('gate', 'compare', 'scale', 'short', 'overflow', 'independent'), default='gate')
    parser.add_argument('--label', required=True)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--workload', default='warm')
    parser.add_argument('--cues', type=int, default=128)
    parser.add_argument('--variant', default='A')
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--rollback-after', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.label):
        parser.error('Invalid scratch label.')
    if args.worker:
        (overflow if args.workload == 'overflow' else worker)(args)
    else:
        campaign(args)
