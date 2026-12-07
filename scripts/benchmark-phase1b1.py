"""Run isolated, sequential Hy-MT diagnostics using synthetic fixtures only."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch

bench = import_module('benchmark-phase1b')
REPO = bench.REPO
ENGINE = REPO / 'engine'
SCRATCH = REPO / '.verification'
BASELINE = SCRATCH / 'phase1b-baseline-engine'
STORE = SCRATCH / 'phase1b-hy-mt' / 'ollama-models'


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha(body):
    return hashlib.sha256(body.encode('utf-8')).hexdigest()


def cold(raw, model):
    if raw('/api/ps').get('models'):
        # This helper is used only after proving a harness-owned listener.
        raw('/api/generate', {'model': model, 'keep_alive': 0, 'stream': False})
    deadline = monotonic() + 15
    while raw('/api/ps').get('models'):
        if monotonic() >= deadline:
            raise RuntimeError('Private daemon still reports a resident model.')
        sleep(.2)


def app_case(root, raw, port, pid, model, env, case, cues, tag, variant, *, long=False, policy='dynamic'):
    if not bench.owner(port, pid):
        raise RuntimeError('Private listener ownership changed.')
    cold(raw, model)
    settings = dict(env)
    settings.pop('AIVD_HYMT_SESSION_REUSE', None)
    if variant not in ('D', 'T'):
        settings['AIVD_HYMT_SESSION_REUSE'] = '0' if variant in ('Z', 'P', 'X') else '1'
    path = BASELINE if variant == 'A' else ENGINE
    command = [sys.executable, '-X', 'utf8', '-B', bench.__file__, '--worker', '--engine', str(path),
               '--root', str(root), '--port', str(port), '--pid', str(pid), '--variant', variant,
               '--case', case, '--cues', str(cues), '--label', tag, '--capture-wire', '--context-policy', policy]
    if long:
        command.append('--long')
    subprocess.run(command, cwd=REPO, env=settings, check=True, timeout=600)
    return json.loads((root / tag / 'summary.json').read_text(encoding='utf-8'))


def diagnostics(root, raw, model, source):
    requests = [row for row in source['results'][0]['requests'] if row['endpoint'] == '/api/chat']
    payloads = [json.loads(row['wire_body']) for row in requests]
    target = payloads[8]
    independent = dict(target, messages=[{'role': 'user', 'content': 'Translate into Vietnamese: The sun rose at dawn.'}])
    prelude = payloads[:8]
    log = root / 'ollama.log'

    def request(payload, label):
        resident_before = raw('/api/ps').get('models', [])
        log_start = log.stat().st_size
        started = perf_counter_ns()
        response = raw('/api/chat', payload, timeout=180)
        wall_ns = perf_counter_ns() - started
        body = json.dumps(payload, ensure_ascii=False)
        return dict(label=label, wire_body=body, wire_digest=sha(body),
                    message_digest=sha(payload['messages'][-1]['content']), resident_before=resident_before,
                    resident_after=raw('/api/ps').get('models', []), response=response, wall_ns=wall_ns,
                    log_offset=[log_start, log.stat().st_size])

    def seeded(payload, seed):
        return dict(payload, options=dict(payload['options'], seed=seed))

    def run(label, prior, targets, *, empty_preload=False, each_cold=False):
        cold(raw, model)
        start = log.stat().st_size
        records = []
        preload = None
        if empty_preload:
            preload_body = dict(model=model, stream=False, keep_alive=target['keep_alive'], options=target['options'])
            preload = dict(payload=preload_body, response=raw('/api/chat', preload_body, timeout=180),
                           resident=raw('/api/ps').get('models', []))
            if not preload['resident']:
                raise RuntimeError('Empty chat did not preload the diagnostic runner.')
        for index, payload in enumerate(prior):
            records.append(request(payload, f'prior-{index+1}'))
        for payload in targets:
            if each_cold:
                cold(raw, model)
            records.append(request(payload, 'target'))
        with log.open('rb') as stream:
            stream.seek(start)
            trace = stream.read()
        (root / f'direct-{label}.log').write_bytes(trace)
        save(root / f'direct-{label}.json', dict(label=label, original_input_digest=source['input_digest'],
             model_digest=source['model_digest'], version=source['ollama_version'], preload=preload, requests=records,
             loads=trace.count(b'server_run_i: model loaded')))
        print(label, [row['response']['message']['content'] for row in records if row['label'] == 'target'], flush=True)

    # The production payload already supplies a seed. Use a different fixed seed only as a diagnostic.
    fixed_seed = 717171
    for repetition in (1, 2):
        pairs = [('A', [], False, True, [target]), ('B', prelude, False, False, [target]),
                 ('C', [], True, False, [target]), ('D', [], True, False, [target] * 4),
                 ('E', prelude[::-1], False, False, [target]), ('F', [independent], False, False, [target]),
                 ('G', [seeded(row, fixed_seed) for row in prelude], False, False, [seeded(target, fixed_seed)]),
                 ('H', [], False, True, [seeded(target, fixed_seed)]),
                 ('I-prefix', [prelude[-1]], False, False, [target])]
        if repetition == 2:
            pairs.reverse()
        for label, prior, preload, each_cold, targets in pairs:
            run(f'{label}-{repetition}', prior, targets, empty_preload=preload, each_cold=each_cold)


def policy_matrix(run):
    for variant in ('D', 'Z', 'J', 'P', 'W', 'X'):
        run('repair-medium', 10, f'policy-{variant}', variant)
    run('repair-expiry', 2, 'policy-T', 'T')
    for repetition in (1, 2, 3):
        variants = [('A', 'dynamic'), ('B', 'dynamic'), ('C4', '4096'), ('C8', '8192'),
                    ('CE', 'adaptive'), ('D', 'dynamic')]
        if repetition % 2 == 0:
            variants.reverse()
        for name, policy in variants:
            variant = 'B' if name.startswith('C') else name
            run('repair-long', 20, f'mixed-{repetition}-{name}', variant, long=True, policy=policy)
        for variant in (('A', 'B', 'D') if repetition % 2 else ('D', 'B', 'A')):
            run('main-long', 20, f'main-{repetition}-{variant}', variant, long=True)
    run('repair-short', 4, 'compatible-C2', 'B', policy='2048')


def runner_canary(root, raw, model, reference):
    source = json.loads(reference.read_text(encoding='utf-8'))
    chats = [row for row in source['results'][0]['requests'] if row['endpoint'] == '/api/chat']
    if len(chats) != 20 or source['model_digest'] != bench.MODEL_DIGEST:
        raise ValueError('Runner canary requires captured mixed-20 wire evidence with the expected model digest.')
    log = root/'ollama.log'

    def send_sequence(label, payloads):
        cold(raw, model)
        start = log.stat().st_size
        records = []
        elapsed = perf_counter_ns()
        for payload in payloads:
            started = perf_counter_ns()
            result = raw('/api/chat', payload, timeout=180)
            records.append(dict(payload=payload, response=result, wall_ns=perf_counter_ns()-started,
                                resident=raw('/api/ps').get('models', [])))
        elapsed = perf_counter_ns()-elapsed
        with log.open('rb') as stream:
            stream.seek(start)
            trace = stream.read()
        (root/f'{label}.log').write_bytes(trace)
        save(root/f'{label}.json', dict(records=records, loads=trace.count(b'server_run_i: model loaded'),
             wall_ns=elapsed, model_digest=source['model_digest'], input_digest=source['input_digest']))

    payloads = [json.loads(row['wire_body']) for row in chats]
    # A frozen replay may use measured token counts from the same rendered prompts. A live
    # warning run cannot assume that a preceding translation will stay the same.
    if any(row['response'].get('prompt_eval_count', 2048) + payload['options']['num_predict'] + 128 > 2048
           for row, payload in zip(chats, payloads)):
        raise ValueError('Fixed 2048 replay would violate the prompt plus generation budget.')
    replay = [dict(payload, options=dict(payload['options'], num_ctx=2048)) for payload in payloads]
    send_sequence('fixed-2048-frozen-replay', replay)
    first = replay[0]
    send_sequence('runner-option-canary', [first, first,
                  dict(first, options=dict(first['options'], num_batch=128)),
                  dict(first, options=dict(first['options'], num_batch=128)), first])


def campaign(args):
    utility = bench.baseline_tools(ENGINE)
    from dubbing import providers

    root = SCRATCH / 'phase1b1-hy-mt' / args.label
    root.mkdir(parents=True, exist_ok=False)
    env = utility.environment()
    harness = utility.Runner(root, {})

    def measure(version, port, process):
        raw, model = providers.ollama_request, providers.OLLAMA_DEFAULT_MODEL
        if version.get('version') != '0.40.16' or not bench.owner(port, process.pid):
            raise RuntimeError(f'Unexpected daemon identity: {version}')
        entry = next(row for row in raw('/api/tags')['models'] if row['name'] == model)
        if entry['digest'] != bench.MODEL_DIGEST or entry['details']['quantization_level'] != 'Q8_0':
            raise RuntimeError('Model identity mismatch.')
        save(root / 'identity.json', dict(version=version, tag=entry, show=raw('/api/show', {'model': model}, timeout=10),
             gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version', '--format=csv,noheader'], text=True).strip(),
             python=sys.version, platform=sys.getwindowsversion()))

        def run(case, cues, tag, variant, **options):
            return app_case(root, raw, port, process.pid, model, env, case, cues, tag, variant, **options)

        if args.suite == 'quality':
            cold_run = run('repair-medium', 10, 'reproduce-A', 'A')
            warm_run = run('repair-medium', 10, 'reproduce-B', 'B')
            for run_result in (cold_run, warm_run):
                print(run_result['variant'], run_result['output'][8]['translation'], flush=True)
            diagnostics(root, raw, model, warm_run)
        if args.suite == 'policy':
            policy_matrix(run)
        if args.suite == 'corpus':
            from hymt_quality_corpus import run_corpus
            run_corpus(root, raw, model, utility.gpu_samples, cold, save, sha)
        if args.suite == 'handoff':
            for variant in ('B', 'D'):
                run('tts-handoff', 1, f'tts-{variant}', variant)
        if args.suite == 'runner':
            runner_canary(root, raw, model, args.reference)

    utility.hy_mt_live(harness, REPO / '.dev', measure=measure, model_store=STORE)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('quality', 'policy', 'corpus', 'handoff', 'runner'), required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--reference', type=Path, help='Captured mixed-20 summary for the frozen runner replay.')
    arguments = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', arguments.label):
        parser.error('--label must contain only letters, digits, hyphens or underscores')
    if arguments.suite == 'runner' and arguments.reference is None:
        parser.error('--reference is required for the runner suite')
    campaign(arguments)
