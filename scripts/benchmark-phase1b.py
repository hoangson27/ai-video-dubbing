"""Phase 1B corpus and opt-in sequential Hy-MT benchmark on a private Ollama."""

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
from pathlib import Path
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
MODEL_DIGEST = '558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6'
FIXTURES = (
    ('en', 'Doctor Lin will not ship 27 batteries to Da Nang on Friday.', 'Bác sĩ Lin sẽ không gửi 27 cục pin đến Đà Nẵng vào thứ Sáu.'),
    ('en', 'Turn off Valve A before the pressure reaches 15 bar.', 'Hãy khóa van A trước khi áp suất đạt 15 bar.'),
    ('zh', '王教授说，今天不能打开北门。', 'Giáo sư Vương nói hôm nay không được mở cổng phía bắc.'),
    ('zh', '把三百克大米倒进干净的锅里。', 'Đổ 300 gram gạo vào nồi sạch.'),
    ('en', 'Maria put the signed inventory into the blue folder.', 'Maria bỏ bản kiểm kê đã ký vào bìa hồ sơ màu xanh.'),
    ('en', 'The second sample arrived at 09:30 and stayed sealed.', 'Mẫu thứ hai đến lúc chín giờ ba mươi và vẫn còn niêm phong.'),
    ('zh', '我把文件交给李经理，请你明天再来。', 'Tôi đưa tài liệu cho quản lý Lý. Bạn hãy quay lại ngày mai.'),
    ('zh', '气温低于零度时，不要用这台泵。', 'Khi nhiệt độ xuống dưới không độ, đừng dùng máy bơm này.'),
)
EXTENSIONS = {
    'en': (' Please record the reading in the shift log and keep a copy in the locked cabinet.'
           ' If the supervisor is absent, leave the original paperwork at the station for the next shift.'),
    'zh': '请先在值班记录上写下读数，再把副本放进上锁的柜子。如果负责人不在，请把原件留在工作站，等下一班同事来领取。',
}


def baseline_tools(engine):
    sys.path.insert(0, str(engine))
    import dubbing
    if Path(dubbing.__file__).resolve().parent.parent != Path(engine).resolve():
        raise RuntimeError('Worker loaded a different engine source tree.')
    spec = importlib.util.spec_from_file_location('phase0_benchmark', Path(__file__).with_name('benchmark-phase0.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def owner(port, pid):
    rows = subprocess.check_output(['netstat', '-ano', '-p', 'TCP'], text=True).splitlines()
    return any(parts[1:3] == [f'127.0.0.1:{port}', '0.0.0.0:0'] and parts[-1] == str(pid)
               for row in rows if (parts := row.split()))


def corpus(cues, long, repair):
    rows = []
    for index in range(cues):
        language, source, _ = FIXTURES[index % len(FIXTURES)]
        if long:
            source += EXTENSIONS[language]
        row = dict(id=str(index+1), text=source, start=index*13., end=index*13.+11.,
                   asr_metadata={'language': language})
        if repair:
            row.update(translation='Tôi đã kiểm tra nội dung của ca làm việc.',
                       translation_generation_issue='Cần kiểm tra lại nội dung do lần dịch trước bị cắt.')
        rows.append(row)
    if repair:
        rows.append(dict(id='manual', text='The key is in the locked cabinet.', start=cues*13., end=cues*13.+3.,
                         asr_metadata={'language': 'en'}, translation='Chìa khóa nằm trong tủ đã khóa.',
                         translation_manual=True, translation_generation_issue='Người dùng sẽ rà soát.'))
    return rows


def worker(args):
    utility = baseline_tools(args.engine)
    from dubbing import perf_trace, providers
    from dubbing.jobs import digest, write_json
    from dubbing.pipeline import Engine, job_options

    destination = args.root / args.label
    destination.mkdir(parents=True, exist_ok=False)
    requests, commits = [], {}
    settings = dict(translation_device='gpu', projects_dir=str(destination/'projects'),
                    ffmpeg_path=str(REPO/'.dev/tools/ffmpeg/bin/ffmpeg.exe'),
                    ffprobe_path=str(REPO/'.dev/tools/ffmpeg/bin/ffprobe.exe'))
    repair = args.case.startswith('repair') or args.case == 'resume'
    rows = corpus(args.cues, args.long, repair)
    options = job_options(dict(source_language='auto', auto_resolve_warnings=True))
    source = destination / 'synthetic-text-input.mp4'
    asr_assets = REPO/'.verification/phase1a-whisper'
    tts_handoff = args.case == 'tts-handoff'
    if tts_handoff:
        settings.update(tts_device='cpu', tts_model_path=str(REPO/'.dev/models/vieneu'))
        options['auto_resolve_warnings'] = False
        rows = [dict(id='1', text='We will start in the morning.', start=0., end=7., asr_metadata={'language': 'en'})]
    if args.case == 'handoff':
        shutil.copy2(asr_assets/'synthetic-5min.mp4', source)
        settings['asr_device'] = 'gpu'
    else:
        source.write_bytes(b'Synthetic translation fixture; no media reads.')
    pause = destination/'pause'
    tracing = False

    def events(event):
        if not tracing:
            return
        with perf_trace.span('benchmark.event_serialization'):
            perf_trace.count('benchmark.encoded_event_bytes', len(json.dumps(event, ensure_ascii=False).encode('utf-8')))
        if event['type'] != 'project':
            return
        for row in event['data']['segments']:
            if row['id'] != 'manual' and row.get('translation') and not row.get('translation_generation_issue'):
                commits.setdefault(row['id'], perf_counter_ns())
        if args.case == 'resume' and len(commits) == 1 and not resume_started:
            pause.touch()

    engine = Engine(destination, settings, None, events, pause_path=pause if args.case == 'resume' else None)
    raw = providers.ollama_request
    context_floor = 2048

    def observe(endpoint, payload=None, **kwargs):
        nonlocal context_floor
        builder_context = payload.get('options', {}).get('num_ctx') if endpoint == '/api/chat' else None
        if endpoint == '/api/chat' and args.variant == 'T' and any(row['endpoint'] == '/api/chat' for row in requests):
            deadline = monotonic() + 15
            while raw('/api/ps').get('models'):
                if monotonic() >= deadline:
                    raise RuntimeError('Expected residency to expire naturally on the TTL test daemon.')
                sleep(.25)
        if endpoint == '/api/chat' and args.context_policy != 'dynamic':
            capacity = max(context_floor, builder_context) if args.context_policy == 'adaptive' else int(args.context_policy)
            context_floor = capacity
            if capacity < builder_context:
                raise ValueError(f'Diagnostic context {capacity} is below the production bound {builder_context}.')
            payload = dict(payload, options=dict(payload['options'], num_ctx=capacity))
        start = perf_counter_ns()
        record = dict(endpoint=endpoint, start_ns=start)
        requests.append(record)
        if endpoint == '/api/chat':
            record.update(prompt_hash=digest(payload), context_tokens=payload.get('options', {}).get('num_ctx'))
            if args.capture_wire:
                body = json.dumps(payload, ensure_ascii=False)
                prompt = payload['messages'][-1]['content']
                record.update(wire_body=body, wire_digest=hashlib.sha256(body.encode()).hexdigest(),
                              message_digest=hashlib.sha256(prompt.encode()).hexdigest(),
                              builder_context_tokens=builder_context)
            if not any(item['endpoint']=='/api/chat' for item in requests[:-1]):
                perf_trace.mark('benchmark.first_chat')
        try:
            result = raw(endpoint, payload, **kwargs)
        except Exception as error:
            record['error'] = type(error).__name__
            raise
        finally:
            record['wall_ns'] = perf_counter_ns()-start
        if endpoint == '/api/chat':
            record.update({name: result.get(name) for name in ('load_duration', 'prompt_eval_duration', 'eval_duration',
                              'prompt_eval_count', 'prompt_eval_cached_count', 'eval_count', 'done_reason')})
            if args.capture_wire:
                record['response'] = result
        elif endpoint in ('/api/tags', '/api/ps'):
            record['models'] = [{key: model.get(key) for key in ('name','digest','size_vram','context_length')}
                                for model in result.get('models', [])]
        elif endpoint == '/api/generate':
            record['keep_alive'] = payload.get('keep_alive')
        return result

    log = args.root / 'ollama.log'

    def measure(label, action):
        nonlocal tracing
        trace, gpu, stop = perf_trace.Trace(), [], threading.Event()
        sampler = threading.Thread(target=utility.gpu_samples, args=(stop, gpu), daemon=True)
        before = raw('/api/ps').get('models', [])
        log_offset = log.stat().st_size
        request_offset, commit_before = len(requests), set(commits)
        sampler.start()
        try:
            sleep(.8)
            started = perf_counter_ns()
            tracing = True
            with perf_trace.capture(trace):
                action()
                perf_trace.mark('benchmark.request_end')
                perf_trace.sample_process_peak()
            ended = perf_counter_ns()
        finally:
            tracing = False
            stop.wait(1.1)
            stop.set()
            sampler.join()
        after = raw('/api/ps').get('models', [])
        with log.open('rb') as stream:
            stream.seek(log_offset)
            daemon_log = stream.read()
        chats = [row for row in requests[request_offset:] if row['endpoint'] == '/api/chat']
        latencies = [row['wall_ns'] for row in chats]
        committed = sorted(value-started for key,value in commits.items() if key not in commit_before)
        tokens = sum(row.get('eval_count') or 0 for row in chats)
        decode_ns = sum(row.get('eval_duration') or 0 for row in chats)
        guards = {'load_count': daemon_log.count(b'server_run_i: model loaded'),
                  'tags': sum(row['endpoint']=='/api/tags' for row in requests[request_offset:]),
                  'ps': sum(row['endpoint']=='/api/ps' for row in requests[request_offset:]),
                  'unloads': sum(row.get('keep_alive') == 0 for row in requests[request_offset:] if row['endpoint']=='/api/generate'),
                  'chats': len(chats), 'commit_count': len(committed)}
        if args.capture_wire:
            (destination/f'{label}.daemon.log').write_bytes(daemon_log)
        result = dict(label=label, wall_ns=ended-started, **guards, model_before=before, model_after=after, gpu=gpu,
                      started_ns=started, ended_ns=ended, requests=requests[request_offset:],
                      first_commit_ns=committed[0] if committed else None, last_commit_ns=committed[-1] if committed else None,
                      cue_per_second=len(committed)*1e9/(ended-started), tok_per_second=tokens*1e9/decode_ns if decode_ns else None,
                      p50_ns=statistics.median(latencies) if latencies else None,
                      p95_ns=statistics.quantiles(latencies,n=20,method='inclusive')[-1] if len(latencies) >= 20 else None)
        perf_trace.write(trace, destination/f'{label}.trace.json')
        return result

    def execute(current):
        with engine.working(current):
            if repair:
                engine._begin_warning_resolution(current)
                engine._repair_warning_inputs(current)
            else:
                engine.stage_translate(current)
            current['status'] = 'ready'

    resume_started = False
    with patch.object(providers, 'ollama_endpoint', return_value=('127.0.0.1', args.port)), \
         patch.object(providers, 'ollama_request', side_effect=observe):
        if not owner(args.port, args.pid):
            raise RuntimeError('Isolated Ollama listener PID does not match the harness process.')
        version = raw('/api/version')['version']
        default = providers.OLLAMA_DEFAULT_MODEL
        model = next(row for row in providers.ollama_models(settings) if row.get('name') == default)
        if model.get('digest') != MODEL_DIGEST or model.get('details',{}).get('quantization_level') != 'Q8_0':
            raise ValueError('Wrong Q8_0 identity on the isolated daemon.')
        if raw('/api/ps').get('models'):
            raise RuntimeError('Expected cold model at worker entry.')
        # Phase 1B exposes the private lease only to this explicitly isolated harness.
        if args.variant not in ('A','S','D','Z','J','P','T') and hasattr(engine, '_translation_process_guard'):
            engine._translation_process_guard = lambda: owner(args.port, args.pid)
        if args.variant in ('W','P'):
            from dubbing.hy_mt import payload
            raw('/api/chat', payload(default, 'gpu', rows[0], options, providers.translation_repeat_penalty(settings)), timeout=180)
        if args.case == 'handoff':
            created = engine.dispatch(dict(action='create_project', source=str(source), prepare_subtitles=False, new_project=True,
                                           options=dict(source_language='vi', auto_resolve_warnings=False)))
            engine.dispatch(dict(action='run', job_id=created['id'], stop_after='extract'))
            model_path, cuda = providers.whisper_model_path, providers.whisper_cuda

            def handoff():
                engine.dispatch(dict(action='run', job_id=created['id'], stop_after='translate'))
                perf_trace.mark('benchmark.after_translation')

            with patch.object(providers, 'whisper_model_path', side_effect=lambda s, _: model_path(s, asr_assets)), \
                 patch.object(providers, 'whisper_cuda', side_effect=lambda _: cuda(asr_assets)):
                result = measure('handoff', handoff)
            job = engine.jobs.load(created['id'])
            write_json(destination/'summary.json', dict(variant=args.variant, workload=args.case, ollama_version=version,
                      model_digest=MODEL_DIGEST, results=[result], cue_count=len(job['segments'])))
            print(destination/'summary.json', flush=True)
            return
        job = engine.jobs.create(source, options, settings=settings, new_project=True)
        job.update(segments=rows, metadata={'duration': (len(rows)+1)*13.})
        engine.jobs.save(job)
        if tts_handoff:
            handoff = {}

            def synthesize():
                with engine.working(job):
                    engine.stage_translate(job)
                    if engine._translation_session is not None:
                        raise RuntimeError('Translation scope is still open at the VieNeu boundary.')
                    handoff['resident_at_tts_entry'] = raw('/api/ps').get('models', [])
                    perf_trace.mark('benchmark.tts_boundary')
                    engine.stage_synthesize(job)
                    handoff['voices_valid'] = engine.voices_valid(job)
                    job['status'] = 'ready'

            result = measure(args.case, synthesize)
            if not handoff['voices_valid']:
                raise RuntimeError('Expected a valid WAV from real CPU TTS.')
            write_json(destination/'summary.json', dict(variant=args.variant, workload=args.case, ollama_version=version,
                       model_digest=MODEL_DIGEST, results=[result], handoff=handoff,
                       audio_measurement=job['segments'][0]['audio_measurement']))
            print(destination/'summary.json', flush=True)
            return
        first = measure(args.case, lambda: execute(job))
        results = [first]
        if args.variant == 'S':
            expiry_started = monotonic()
            deadline = expiry_started+14
            while raw('/api/ps').get('models') and monotonic() < deadline:
                sleep(.3)
            first['shared_expired_observed'] = not raw('/api/ps').get('models')
            first['shared_expiry_seconds_after_sampling'] = monotonic()-expiry_started
        if args.case == 'resume':
            if job['status'] != 'paused' or first['commit_count'] != 1:
                raise RuntimeError(f'Expected one committed cue before pause: {first["commit_count"]}')
            pause.unlink()
            resume_started = True
            job = engine.jobs.load(job['id'])
            results.append(measure('resume-remaining', lambda: execute(job)))
        if not repair:
            reopened = engine.jobs.load(job['id'])
            results.append(measure('reopen-artifact', lambda: execute(reopened)))
    if repair and (job['segments'][-1]['translation'] != 'Chìa khóa nằm trong tủ đã khóa.'
                   or not job['segments'][-1].get('translation_manual')
                   or job['segments'][-1].get('translation_generation_issue') != 'Người dùng sẽ rà soát.'):
        raise RuntimeError('Manual cue changed.')
    write_json(destination/'summary.json', dict(variant=args.variant, workload=args.case, ollama_version=version,
               model_digest=MODEL_DIGEST, input_digest=digest(corpus(args.cues,args.long,repair), options), results=results,
               output=[{key:row.get(key) for key in ('id','text','translation','translation_generation_issue','translation_manual')}
                       for row in job['segments']]))
    print(destination/'summary.json', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', default='gate')
    parser.add_argument('--engine', type=Path, default=REPO/'engine')
    parser.add_argument('--baseline', type=Path, default=REPO/'.verification/phase1b-baseline-engine')
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--root', type=Path)
    parser.add_argument('--port', type=int)
    parser.add_argument('--pid', type=int)
    parser.add_argument('--variant', default='A')
    parser.add_argument('--case', default='main')
    parser.add_argument('--label', default='bench')
    parser.add_argument('--cues', type=int, default=8)
    parser.add_argument('--long', action='store_true')
    parser.add_argument('--capture-wire', action='store_true', help='Save exact synthetic request bodies and replies.')
    parser.add_argument('--context-policy', choices=('dynamic','2048','4096','8192','adaptive'), default='dynamic')
    args = parser.parse_args()
    if args.worker:
        return worker(args)
    if args.run not in ('gate','smoke','compare','quality'):
        parser.error('--run requires gate, smoke, compare or quality')
    if not args.label or not args.label.replace('-', '').replace('_', '').isalnum():
        parser.error('--label must contain letters, digits, hyphens or underscores')
    module = baseline_tools(args.baseline)
    scratch = REPO/'.verification/phase1b-hy-mt'
    root = scratch/(args.run if args.label == 'bench' else f'{args.run}-{args.label}')
    root.mkdir(parents=True, exist_ok=False)
    runner = module.Runner(root, {})
    runtime = REPO/'.dev'

    def measure(version, port, process):
        print(f'Isolated Ollama {version}, port {port}, logs {root}', flush=True)
        tasks = [('main-short',8,False,1),('main-long',20,True,1),('repair-short',4,False,1),
                 ('repair-medium',10,False,1),('repair-long',20,True,1),('resume',4,False,1)]
        if args.run == 'smoke':
            tasks = [('repair-short',4,False,1)]
        elif args.run == 'quality':
            tasks = [('repair-medium',10,False,4)]
        elif args.run == 'compare':
            tasks = [(case,cues,long,3 if long else 5 if cues <= 8 and case != 'resume' else 1)
                     for case,cues,long,_ in tasks]
            tasks += [('repair-scale',20,False,1),('handoff',0,False,1)]
        env = module.environment()
        env.pop('AIVD_HYMT_SESSION_REUSE', None)
        for case, cues, long, reps in tasks:
            for index in range(1,reps+1):
                variants = ('A',) if args.run=='gate' else ('A','B') if index%2 else ('B','A')
                if args.run=='compare' and case in ('repair-medium','resume'):
                    variants = (*variants,'C')
                if args.run=='compare' and case=='repair-short' and index==1:
                    variants = (*variants,'S','W')
                if args.run=='quality' and index==1:
                    variants = (*variants,'S')
                if case=='handoff':
                    variants = ('B',)
                for variant in variants:
                    selected = args.baseline if variant=='A' else args.engine
                    worker_env = dict(env, AIVD_HYMT_SESSION_REUSE='0' if variant=='C' else '1')
                    from dubbing import providers
                    if not owner(port, process.pid):
                        raise RuntimeError('Private daemon lost ownership of its listener.')
                    with patch.object(providers,'ollama_endpoint',return_value=('127.0.0.1',port)):
                        if providers.ollama_request('/api/ps').get('models'):
                            providers.ollama_request('/api/generate', {'model': providers.OLLAMA_DEFAULT_MODEL,
                                                                     'keep_alive': 0, 'stream': False})
                            deadline = monotonic()+10
                            while providers.ollama_request('/api/ps').get('models'):
                                if monotonic() > deadline:
                                    raise RuntimeError('Private daemon model did not unload before cold repetition.')
                                sleep(.25)
                    cmd = [sys.executable,'-X','utf8','-B',__file__,'--worker','--engine',str(selected.resolve()),
                           '--root',str(root),'--port',str(port),'--pid',str(process.pid),'--variant',variant,
                           '--case',case,'--cues',str(cues),'--label',f'{case}-{index}-{variant}']
                    if long:
                        cmd.append('--long')
                    subprocess.run(cmd, cwd=REPO, env=worker_env, check=True, timeout=2400)

    module.hy_mt_live(runner, runtime, measure=measure, model_store=scratch/'ollama-models')


if __name__ == '__main__':
    main()
