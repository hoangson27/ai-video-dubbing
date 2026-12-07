"""Synthetic reference corpus and lexical checks for the Phase 1B.1 live harness."""

import json
import re
import threading
import unicodedata
from pathlib import Path
from time import perf_counter_ns


CORPUS = Path(__file__).with_suffix('.tsv')
NEIGHBORS = {
    25: 'Chiếc chìa khóa dự phòng đã được giao lại.',
    26: 'Cô ấy đã mang đến hai máy bơm.',
    50: 'Có hai bộ lọc với kích thước khác nhau trên bàn.',
}


def cases():
    for line in CORPUS.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        yield line.split('\t')


def normalize(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().split())


def flags(text, checks, language):
    text = normalize(text)
    failures = []
    for rule in checks.split('|'):
        label, alternatives = rule.split(':', 1)
        if label.startswith(('en_', 'zh_')):
            rule_language, label = label.split('_', 1)
            if rule_language != language:
                continue
        aliases = alternatives.split('~' if '~' in alternatives else '/')
        if not any(re.search(r'(?<!\w)' + re.escape(normalize(alias)) + r'(?!\w)', text) for alias in aliases):
            failures.append(rule)
    return failures


def run_corpus(root, raw, model, gpu_samples, cold, save, sha):
    from dubbing import providers
    from dubbing.hy_mt import payload
    from dubbing.pipeline import job_options

    options = job_options({'source_language': 'auto'})
    penalty = providers.translation_repeat_penalty({})
    inputs = []
    for index, (english, chinese, reference, checks) in enumerate(cases(), 1):
        for language, source in (('en', english), ('zh', chinese)):
            cue = dict(id=f'{index:02d}-{language}', text=source, asr_metadata={'language': language})
            neighbor = NEIGHBORS.get(index)
            body = payload(model, 'gpu', cue, options, penalty, context=({'text': neighbor},) if neighbor else ())
            body['keep_alive'] = '10s'
            inputs.append(dict(cue=cue, reference=reference, checks=checks, neighbor=neighbor, body=body))
    if len(inputs) != 100:
        raise ValueError('The reference corpus must contain 100 EN/ZH cues.')
    digest = sha(json.dumps(inputs, ensure_ascii=False))
    save(root / 'corpus-inputs.json', dict(input_digest=digest, inputs=inputs))
    output = root / 'corpus.jsonl'
    log = root / 'ollama.log'
    gpu, stop = [], threading.Event()
    sampler = threading.Thread(target=gpu_samples, args=(stop, gpu), daemon=True)
    sampler.start()
    try:
        with output.open('x', encoding='utf-8') as stream:
            for group in range(10):
                batch = inputs[group*10:group*10+10]
                variants = ('cold', 'warm') if group % 2 == 0 else ('warm', 'cold')
                for variant in variants:
                    cold(raw, model)
                    for row in batch:
                        if variant == 'cold':
                            cold(raw, model)
                        before = raw('/api/ps').get('models', [])
                        start_at = log.stat().st_size
                        started = perf_counter_ns()
                        reply = raw('/api/chat', row['body'], timeout=180)
                        elapsed = perf_counter_ns() - started
                        text = reply.get('message', {}).get('content', '')
                        language = row['cue']['asr_metadata']['language']
                        rule_flags = flags(text, row['checks'], language)
                        if not text.strip() or reply.get('done_reason') == 'length':
                            rule_flags.append('generation:empty-or-length')
                        result = dict(id=row['cue']['id'], variant=variant, group=group+1, input_digest=digest,
                                      wire_digest=sha(json.dumps(row['body'], ensure_ascii=False)),
                                      before=before, after=raw('/api/ps').get('models', []),
                                      log_offset=[start_at, log.stat().st_size], wall_ns=elapsed, response=reply,
                                      flags=rule_flags)
                        stream.write(json.dumps(result, ensure_ascii=False) + '\n')
                        stream.flush()
                print(f'Corpus batch {group+1}/10 recorded.', flush=True)
    finally:
        stop.set()
        sampler.join()
        save(root / 'corpus-gpu.json', gpu)
