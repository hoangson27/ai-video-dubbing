"""Run local Phase 0 measurements in new, disposable roots under .verification."""

import argparse
import copy
import importlib.metadata
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "engine"))

from dubbing.jobs import Jobs, file_digest, fingerprint, read_json, safe_tree
from dubbing import perf_trace, providers
from dubbing.pipeline import Engine, job_options
from dubbing.source_repair import repair_source_warnings
from dubbing.timing_workflow import alignment_input_key


def environment():
    env = dict(os.environ)
    for key in ("AIVD_DEV_MODE", "AIVD_DEV_ROOT", "AIVD_PERF_TRACE"):
        env.pop(key, None)
    return env


def gpu_samples(stop, rows):
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return
    while not stop.is_set():
        try:
            result = subprocess.run(
                [executable, "--query-gpu=index,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            now = perf_counter_ns()
            for line in result.stdout.splitlines():
                index, used, utilization = (part.strip() for part in line.split(","))
                if used.isdecimal() and utilization.isdecimal():
                    rows.append({"ns": now, "gpu_index": int(index), "used_mib": int(used), "util_pct": int(utilization)})
        except (OSError, subprocess.SubprocessError, ValueError):
            return
        stop.wait(1)


class Runner:
    def __init__(self, root, settings):
        self.root = root
        self.settings = settings
        self.runs = []

    def run(self, label, action, *, sample_gpu=False, **args):
        trace_path = self.root / f"{label}.trace.json"
        env = dict(environment(), AIVD_PERF_TRACE=str(trace_path))
        payload = json.dumps({"data_dir": str(self.root), "settings": self.settings, "action": action, **args}).encode()
        samples = []
        finished = threading.Event()
        sampler = threading.Thread(target=gpu_samples, args=(finished, samples), daemon=True)
        if sample_gpu:
            sampler.start()
        started = perf_counter_ns()
        try:
            process = subprocess.run(
                [sys.executable, "-X", "utf8", "-B", "-u", "-m", "dubbing"],
                cwd=REPO / "engine", input=payload, capture_output=True, env=env, timeout=3000,
            )
            ended = perf_counter_ns()
        finally:
            finished.set()
            if sample_gpu:
                sampler.join()
        parsed_at = perf_counter_ns()
        terminal = None
        for line in process.stdout.splitlines():
            event = json.loads(line)
            if event["type"] in ("result", "error"):
                terminal = event
        row = dict(label=label, action=action, wall_ns=ended - started, output_bytes=len(process.stdout),
                   harness_parse_ns=perf_counter_ns() - parsed_at, exit_code=process.returncode, gpu_samples=samples)
        if trace_path.is_file():
            trace = read_json(trace_path)
            row["trace"] = trace_path.name
            row["launch_to_module_ns"] = trace["markers_ns"]["cli.module_entered"] - started
        self.runs.append(row)
        self.report()
        if process.returncode or not terminal or terminal["type"] != "result":
            raise RuntimeError(f"{label}: CLI failed ({process.returncode}): "
                               f"{terminal.get('message') if terminal else 'missing terminal event'}")
        return terminal["data"]

    def report(self, **extra):
        path = self.root / "summary.json"
        previous = read_json(path) if path.is_file() else {}
        previous.update(extra, runs=self.runs)
        path.write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding="utf-8")


def copied_project(runner, origin):
    safe_tree(origin)
    for file in origin.rglob("*"):
        safe_tree(file)
    copied = runner.root / "fixture"
    shutil.copytree(origin, copied)
    pending = read_json(copied / "project.json")
    pending["settings"] = runner.settings
    (copied / "project.json").write_text(json.dumps(pending, ensure_ascii=False), encoding="utf-8")
    jobs = Jobs(runner.root)
    original = jobs._paths(pending, origin, False)
    job = jobs.open_project(copied)
    if original["alignment_receipt"]["input_key"] != alignment_input_key(original):
        raise ValueError("Fixture did not start with a current alignment receipt.")
    job["alignment_receipt"]["input_key"] = alignment_input_key(job)
    engine = Engine(runner.root, runner.settings, None, lambda _: None)
    if not engine.alignment_current(job, verify_files=True) or not engine.voices_valid(job):
        raise ValueError("Relocated fixture did not pass the audio checks.")
    job["stages"]["align"]["key"] = engine.stage_key(job, "align")
    jobs.save(job)
    return job


def d0(runner, project):
    old = file_digest(project / "project.json")
    job = copied_project(runner, project)
    source = Path(job["artifacts"].get("subtitle_clean_source", job["source"]))
    runner.report(cache_state="warm artifact, fresh Python", source_sha256=file_digest(source),
                  translation_identity=job.get("translation_identity"),
                  source_seconds=job["metadata"]["duration"], cue_count=len(job["segments"]))
    output = runner.run("d0-reexport", "export", job_id=job["id"], verify_packets=True, sample_gpu=True)
    actual = Path(output["output"]).resolve()
    if not actual.is_file() or not actual.is_relative_to(runner.root):
        raise RuntimeError("Export did not publish a scratch artifact.")
    unchanged = old == file_digest(project / "project.json")
    runner.report(output_bytes=actual.stat().st_size, source_manifest_unchanged=unchanged)
    if not unchanged:
        raise RuntimeError("Original fixture manifest changed while benchmarking.")


def d1(runner, runtime):
    for relative in ("models/vieneu", "models/whisper", "runtime/whisper-cuda"):
        original = runtime / relative
        if original.is_dir():
            shutil.copytree(original, runner.root / relative)
    runner.settings["tts_model_path"] = str(runner.root / "models" / "vieneu")
    runner.report(cache_state="fresh scratch model sessions and artifacts; synthetic media; translation imported")
    seed = runner.run("d1-fixture-voice", "preview_voice", voice="", speed=1.0, sample_gpu=True)
    ffmpeg = runner.settings["ffmpeg_path"]
    loop = runner.root / "loop.wav"
    source = runner.root / "synthetic-5min.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-i", seed["path"], "-af", "apad", "-t", "30", str(loop)], check=True)
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=12",
                    "-stream_loop", "-1", "-i", str(loop), "-t", "300", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(source)], check=True)
    runner.report(source_sha256=file_digest(source), source_seconds=300)
    start = perf_counter_ns()
    project = runner.run("d1-create", "create_project", source=str(source), prepare_subtitles=True,
                         options={"source_language": "vi", "auto_resolve_warnings": False, "fit_speech_to_cues": True})
    in_scope = perf_counter_ns()
    identity = project["id"]
    asr = runner.run("d1-asr", "run", job_id=identity, stop_after="transcribe", sample_gpu=True)
    paths = runner.root / "fixture-translation.json"
    texts = ("Đây là âm thanh kiểm thử.", "Đây là câu nói tiếng Việt.", "Đây là một đoạn thử giọng.")
    translated = [dict(id=row["id"], start=row["start"], end=row["end"], text=texts[index % len(texts)],
                       translation=texts[index % len(texts)]) for index, row in enumerate(asr["segments"])]
    paths.write_text(json.dumps({"segments": translated}, ensure_ascii=False), encoding="utf-8")
    runner.run("d1-import-translation", "import_artifact", job_id=identity, stage="translate", path=str(paths))
    result = runner.run("d1-tts-align-mux", "run", job_id=identity, sample_gpu=True)
    end = perf_counter_ns()
    runner.report(segments=len(translated), synthetic_in_scope_ns=end - in_scope, synthetic_e2e_ns=end - start,
                  completed=result["status"] == "completed")
    if result["status"] != "completed":
        raise RuntimeError("Synthetic D1 did not reach a verified output.")
    runner.run("d1-reexport", "export", job_id=identity, verify_packets=True)
    if translated:
        runner.run("d1-manual-edit", "edit_segment", job_id=identity, segment_id=translated[0]["id"],
                   text="Đây là nội dung chỉnh sửa trong bài kiểm thử.")


def d5(runner):
    source = runner.root / "snapshot-only.mp4"
    source.write_bytes(b"synthetic manifest source")
    example = runner.run("d5-create", "create_project", source=str(source))
    jobs = Jobs(runner.root)
    identity = example["id"]
    base = jobs.load(identity)
    for size in (128, 1300, 2696, 5000):
        job = copy.deepcopy(base)
        job["metadata"] = {"duration": 4 * size}
        job["segments"] = [
            {"id": str(index), "start": 4 * index, "end": 4 * index + 2,
             "text": "A synthetic line for playback.", "translation": "Đây là câu thử hiển thị."}
            for index in range(size)
        ]
        jobs.save(job)
        jobs.view(job)
        samples = []
        for _ in range(5):
            start = perf_counter_ns()
            payload = json.dumps(jobs.view(job), ensure_ascii=False, allow_nan=False).encode()
            encoded = perf_counter_ns()
            json.loads(payload)
            samples.append((encoded - start, perf_counter_ns() - encoded))
        runner.runs.append({"label": f"d5-in-process-{size}", "cue_count": size,
                            "project_view_encode_p50_ns": statistics.median(sample[0] for sample in samples),
                            "json_parse_p50_ns": statistics.median(sample[1] for sample in samples),
                            "project_bytes": len(payload)})
        runner.run(f"d5-cli-{size}", "get_job", job_id=identity)


def measured(runner, label, callback, *, sample_gpu=False):
    trace = perf_trace.Trace()
    rows, stop = [], threading.Event()
    sampler = threading.Thread(target=gpu_samples, args=(stop, rows), daemon=True)
    if sample_gpu:
        sampler.start()
    started = perf_counter_ns()
    try:
        with perf_trace.capture(trace):
            perf_trace.mark('benchmark.start')
            result = callback()
            perf_trace.mark('benchmark.end')
        return result
    finally:
        ended = perf_counter_ns()
        if sample_gpu:
            # Observe both sides of the request for the device-wide sampler.
            sleep(1.3)
            stop.set()
            sampler.join()
        path = runner.root / f'{label}.trace.json'
        perf_trace.write(trace, path)
        runner.runs.append(dict(label=label, wall_ns=ended-started, trace=path.name, gpu_samples=rows))
        runner.report()


def benchmark_engine(runner):
    def send(event):
        with perf_trace.span('cli.json_encode'):
            payload = (json.dumps(event, ensure_ascii=False, allow_nan=False) + '\r\n').encode('utf-8')
        perf_trace.count('benchmark.encoded_event_bytes', len(payload))

    return Engine(runner.root, runner.settings, None, send)


def repair_fixture(runner, fixture):
    source = runner.root / 'synthetic-5min.mp4'
    shutil.copy2(fixture / source.name, source)
    engine = benchmark_engine(runner)
    project = engine.dispatch({'action': 'create_project', 'source': str(source), 'prepare_subtitles': False,
                               'options': {'source_language': 'vi', 'auto_resolve_warnings': False}})
    engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'extract'})
    return engine, engine.jobs.load(project['id'])


def whisper_repair(runner, runtime, fixture):
    for relative in ('models/whisper', 'runtime/whisper-cuda'):
        shutil.copytree(runtime / relative, runner.root / relative)
    runner.settings['asr_device'] = 'gpu'
    engine, job = repair_fixture(runner, fixture)
    job['segments'] = [dict(id=str(index), start=max(0., offset-.2), end=offset+3.7,
                            text='Mẫu nhận dạng cần rà soát.', asr_warning='Benchmark tiếng Việt')
                       for index, offset in enumerate((0., 30., 60.), 1)]
    original = copy.deepcopy(job['segments'])
    issues = [dict(segment_id=row['id'], code='source_asr') for row in original]
    model = providers.whisper_model_path(engine.settings, runner.root) / 'model.bin'
    runner.report(fixture_sha256=file_digest(fixture / 'synthetic-5min.mp4'), settings_mode='gpu',
                  model_sha256=file_digest(model), model_name=model.parent.name)
    results = measured(runner, 'whisper-three-windows', lambda: repair_source_warnings(engine, job, issues),
                       sample_gpu=True)
    receipts = [read_json(path) for path in sorted(engine.jobs.directory(job['id']).glob('03-transcript/source-repair-*.json'))]
    runner.report(outcomes=results, before=original, after=job['segments'], windows=receipts)
    if len(receipts) != len(issues) or any(not receipt['recognized'] for receipt in receipts):
        raise RuntimeError('Expected three real recognition responses.')


def vieneu_passes(runner, runtime, fixture):
    model = runner.root / 'models' / 'vieneu'
    shutil.copytree(runtime / 'models' / 'vieneu', model)
    runner.settings.update(tts_model_path=str(model), tts_device='cpu')
    engine, job = repair_fixture(runner, fixture)
    texts = ('Chúng ta sẽ bắt đầu vào buổi sáng.', 'Sau đó mọi người cùng nhau tiếp tục.',
             'Chúng tôi sẽ kết thúc khi trời tối.')
    job['segments'] = [dict(id=str(i), text=text, translation=text, start=i*5., end=(i+1)*5.)
                       for i, text in enumerate(texts)]
    runner.report(fixture_sha256=file_digest(fixture / 'synthetic-5min.mp4'), case_note='Real ONNX, fixed shortening response only',
                  model_files=[dict(name=path.name, sha256=file_digest(path)) for path in sorted((model/'onnx_update').glob('*.onnx'))])
    measured(runner, 'vieneu-cold-three-cues', lambda: engine.stage_synthesize(job))
    row = job['segments'][0]
    base_frames = row['audio_measurement']['frames']
    row['timing_quality'] = dict(status='blocked', findings=[dict(code='timing_overflow', metrics=dict(
        capacity_frames=48_000 * 1.4, audio_frames=base_frames))])
    engine._begin_warning_resolution(job, explicit=True)
    name = providers.OLLAMA_DEFAULT_MODEL

    def shortening(endpoint, payload=None, **kwargs):
        if endpoint == '/api/tags':
            return {'models': [{'model': name, 'digest': 'fixture-shortening-only', 'size': 1}]}
        if endpoint != '/api/chat' or payload['model'] != name:
            raise RuntimeError('Unexpected request in the ONNX-only benchmark.')
        return {'done': True, 'done_reason': 'stop', 'message': {'content': 'Ta bắt đầu buổi sáng.'}}

    with patch.object(providers, 'ollama_request', side_effect=shortening):
        changed, _ = measured(runner, 'vieneu-trial', lambda: engine._fit_warning_speech(job))
    trial = Path(row['audio_path'])
    trial_digest = file_digest(trial)
    trial_frames = row['audio_measurement']['frames']
    measured(runner, 'vieneu-reuse-selected-wav', lambda: engine.stage_synthesize(job))
    reused = Path(row['audio_path']) == trial and file_digest(trial) == trial_digest
    # Test the shared artifact cache independently of the existing selection.
    third = job['segments'][2]
    third.update(audio_path=None, audio_key=None)
    measured(runner, 'vieneu-shared-cache', lambda: engine.stage_synthesize(job))
    third['translation'] = 'Chúng ta gặp lại nhau vào ngày mai.'
    measured(runner, 'vieneu-one-new-cue', lambda: engine.stage_synthesize(job))
    runner.report(base_frames=base_frames, trial_frames=trial_frames, trial_applied=changed, trial_reused=reused,
                  trial_sha256=trial_digest, outputs=[dict(id=item['id'], measurement=item['audio_measurement'])
                                                     for item in job['segments']])
    if not (changed and reused and engine.voices_valid(job)):
        raise RuntimeError('Expected a selected trial WAV to be reused and all output WAVs to validate.')


HY_MT_DIGEST = '558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6'


def isolated_port():
    # Confirm that the current security context permits a self-owned connection
    # before copying artifacts or starting any daemon.
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        with socket.create_connection(listener.getsockname(), timeout=2):
            return listener.getsockname()[1]


def hy_mt_live(runner, runtime, *, measure=None, model_store=None):
    port = isolated_port()
    store = runtime / 'models' / 'ollama'
    safe_tree(store)
    models = model_store or runner.root / 'ollama-models'
    relative = Path('manifests-v2/ollama.com/library/hy-mt3/1.8b-q8_0')
    manifest = store / relative
    safe_tree(manifest)
    if file_digest(manifest) != HY_MT_DIGEST:
        raise RuntimeError('The installed Hy-MT model manifest digest differs from the baseline.')
    allowed = read_json(manifest)
    (models / relative).parent.mkdir(parents=True, exist_ok=True)
    (models / 'blobs').mkdir(exist_ok=True)
    for path in (models / relative, models / 'blobs' / f'sha256-{HY_MT_DIGEST}'):
        if not path.exists():
            shutil.copy2(manifest, path)
        if file_digest(path) != HY_MT_DIGEST:
            raise RuntimeError('Isolated Hy-MT manifest does not match the installed manifest.')
    for artifact in (allowed['config'], *allowed['layers']):
        algorithm, digest = artifact['digest'].split(':', 1)
        if algorithm != 'sha256' or len(digest) != 64 or not all(c in '0123456789abcdef' for c in digest):
            raise RuntimeError('Invalid Hy-MT blob digest.')
        blob = Path('blobs') / f'sha256-{digest}'
        safe_tree(store / blob)
        if not (models / blob).exists():
            shutil.copy2(store / blob, models / blob)
        if file_digest(models / blob) != digest:
            raise RuntimeError('Hy-MT blob integrity check failed.')
    keyfile = runner.root / 'ollama-home'
    keyfile.mkdir()
    env = dict(environment(), OLLAMA_HOST=f'127.0.0.1:{port}', OLLAMA_MODELS=str(models), OLLAMA_NO_CLOUD='1',
               USERPROFILE=str(keyfile))
    with (runner.root / 'ollama.log').open('wb') as log:
        process = subprocess.Popen([str(runtime / 'tools/ollama/ollama.exe'), 'serve'], env=env, cwd=runner.root,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            with patch.object(providers, 'ollama_endpoint', return_value=('127.0.0.1', port)):
                deadline = monotonic() + 40
                while process.poll() is None:
                    sockets = subprocess.check_output(['netstat', '-ano', '-p', 'TCP'], text=True)
                    owned = any(parts[1:3] == [f'127.0.0.1:{port}', '0.0.0.0:0'] and parts[-1] == str(process.pid)
                                for line in sockets.splitlines() if (parts := line.split()))
                    if not owned:
                        if monotonic() >= deadline:
                            raise RuntimeError('Could not verify ownership of the isolated Ollama listener.')
                        sleep(.5)
                        continue
                    try:
                        version = providers.ollama_request('/api/version', timeout=2)
                        break
                    except (providers.OllamaUnavailable, providers.OllamaHTTPError):
                        if monotonic() >= deadline:
                            raise RuntimeError('Isolated Ollama did not become ready.')
                        sleep(.5)
                else:
                    raise RuntimeError(f'Isolated Ollama exited with {process.returncode}.')
                if process.poll() is not None:
                    raise RuntimeError('Isolated Ollama exited during startup.')
                if measure is None:
                    measure_hy_mt(runner, version)
                else:
                    measure(version, port, process)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=20)


def measure_hy_mt(runner, version):
    name = providers.OLLAMA_DEFAULT_MODEL
    tags = providers.ollama_models()
    model = next(item for item in tags if item.get('name') == name)
    if model.get('digest') != HY_MT_DIGEST or model.get('details', {}).get('quantization_level') != 'Q8_0':
        raise RuntimeError('Unexpected model on benchmark endpoint.')
    if providers.ollama_request('/api/ps').get('models'):
        raise RuntimeError('Expected a cold private daemon.')
    runner.settings['translation_device'] = 'gpu'
    engine = benchmark_engine(runner)
    fixture = runner.root / 'synthetic-translation-only.mp4'
    fixture.write_bytes(b'Synthetic translation fixture, no media reads')
    options = job_options({'source_language': 'en', 'auto_resolve_warnings': True})
    job = engine.jobs.create(fixture, options, settings=engine.settings, new_project=True)
    sources = ('Bring the water to a gentle boil before adding the rice.', 'Stir slowly until the mixture thickens.',
               'Keep the lid closed for the next few minutes.', 'Reduce the heat and add a pinch of salt.',
               'Wait until the pot has cooled before serving.', 'Save the remaining broth for tomorrow.',
               'Cut the vegetables into thin slices.', 'Turn off the stove before leaving the kitchen.')
    job['segments'] = [dict(id=str(i), text=text, start=i*4., end=i*4.+3.5) for i, text in enumerate(sources)]
    raw = providers.ollama_request
    requests = []

    def timed_http(endpoint, payload=None, **kwargs):
        started = perf_counter_ns()
        result = raw(endpoint, payload, **kwargs)
        row = dict(endpoint=endpoint, duration_ns=perf_counter_ns()-started)
        if endpoint == '/api/chat':
            row.update({key: result.get(key) for key in ('load_duration', 'prompt_eval_duration', 'eval_duration',
                                                        'prompt_eval_count', 'eval_count', 'total_duration', 'done_reason')})
        elif endpoint == '/api/ps':
            row['resident'] = result.get('models', [])
        requests.append(row)
        return result

    def measure(label, callback, cues):
        requests.clear()
        before = raw('/api/ps').get('models', [])
        try:
            measured(runner, label, callback, sample_gpu=True)
        finally:
            after = raw('/api/ps').get('models', [])
            chat = [row for row in requests if row['endpoint'] == '/api/chat']
            latencies = sorted(row['duration_ns'] for row in chat)
            stats = dict(chat_count=len(chat), metadata_lookups=sum(row['endpoint'] == '/api/tags' for row in requests),
                         observed_loads_over_100ms=sum((row.get('load_duration') or 0) >= 100_000_000 for row in chat),
                         cue_per_second=cues*1e9/runner.runs[-1]['wall_ns'])
            ticks = sum(row.get('eval_duration') or 0 for row in chat)
            if ticks:
                stats['decode_tokens_per_second'] = sum(row.get('eval_count') or 0 for row in chat)*1e9/ticks
            if len(chat) >= 2:
                stats['p50_http_ns'] = statistics.median(latencies)
            if len(chat) >= 20:
                stats['p95_http_ns'] = statistics.quantiles(latencies, n=20, method='inclusive')[-1]
            runner.runs[-1].update(stats=stats, requests=list(requests), model_before=before, model_after=after)
            runner.report()

    from dubbing.hy_mt import payload
    base_payload = payload(name, 'gpu', job['segments'][0], job['options'],
                           providers.translation_repeat_penalty(engine.settings))
    runner.report(model=model, ollama_version=version, sources=sources, prompt_version=providers.translation_prompt_version(engine.settings),
                  settings_mode='gpu', single_cue_context=base_payload['options']['num_ctx'])
    with patch.object(providers, 'ollama_request', side_effect=timed_http):
        measure('hy-mt-cold-single', lambda: providers.ollama_request('/api/chat', base_payload, timeout=120), 1)
        measure('hy-mt-warm-single', lambda: providers.ollama_request('/api/chat', base_payload, timeout=120), 1)
        providers.ollama_request('/api/generate', {'model': name, 'keep_alive': 0, 'stream': False}, timeout=30)
        measure('hy-mt-main', lambda: engine.stage_translate(job), len(sources))
        repair_ids = [row['id'] for row in job['segments'][:4]]
        for row in job['segments'][:4]:
            row['translation_generation_issue'] = 'Kết quả cần rà soát.'
        engine._begin_warning_resolution(job, explicit=True)
        measure('hy-mt-warning-four-cues', lambda: engine._repair_warning_inputs(job), len(repair_ids))
    runner.report(translations=[dict(id=row['id'], translation=row.get('translation'),
                                     generation_issue=row.get('translation_generation_issue')) for row in job['segments']])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("d0", "d1", "d5", "whisper-repair", "vieneu-passes", "hy-mt-live"))
    parser.add_argument("--runtime", type=Path, default=REPO / ".dev")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--fixture", type=Path, help="Path to the synthetic D1 scratch directory")
    args = parser.parse_args()
    if args.case == "d0" and args.project is None:
        parser.error("d0 requires --project")
    if args.case in ('whisper-repair', 'vieneu-passes') and args.fixture is None:
        parser.error(f"{args.case} requires --fixture")
    for key in ('AIVD_DEV_MODE', 'AIVD_DEV_ROOT', 'AIVD_PERF_TRACE'):
        os.environ.pop(key, None)
    runtime = args.runtime.resolve(strict=True)
    scratch = REPO / ".verification"
    scratch.mkdir(exist_ok=True)
    safe_tree(scratch)
    root = Path(tempfile.mkdtemp(prefix=f"p0-{args.case}-", dir=scratch)).resolve()
    print(f"Scratch: {root}", flush=True)
    media = runtime / "tools" / "ffmpeg" / "bin"
    runner = Runner(root, {"ffmpeg_path": str(media / "ffmpeg.exe"), "ffprobe_path": str(media / "ffprobe.exe"),
                           "tts_model_path": str(runtime / "models" / "vieneu"), "projects_dir": str(root / "projects")})
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    runner.report(case=args.case, base_commit=revision, python=sys.version.split()[0],
                  packages={name: importlib.metadata.version(name) for name in (
                      "faster-whisper", "ctranslate2", "av", "vieneu", "onnxruntime")})
    if args.case == "d0":
        d0(runner, args.project.resolve(strict=True))
    elif args.case == "d1":
        d1(runner, runtime)
    elif args.case == 'd5':
        d5(runner)
    elif args.case == 'hy-mt-live':
        hy_mt_live(runner, runtime)
    else:
        action = whisper_repair if args.case == 'whisper-repair' else vieneu_passes
        action(runner, runtime, args.fixture.resolve(strict=True))


if __name__ == "__main__":
    main()
