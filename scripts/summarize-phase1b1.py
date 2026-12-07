"""Summarize wire evidence from a completed Phase 1B.1 scratch campaign."""

import argparse
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from hymt_quality_corpus import normalize


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def spread(values):
    if not values:
        return None
    median = statistics.median(values)
    return dict(n=len(values), median=median, minimum=min(values), maximum=max(values),
                mad=statistics.median(abs(value-median) for value in values))


def app_run(path):
    summary = read(path)
    run = summary['results'][0]
    requests = [item for item in run['requests'] if item['endpoint'] == '/api/chat']
    responses = [item['response'] for item in requests if 'response' in item]
    details = [json.loads(item['wire_body']) for item in requests if 'wire_body' in item]
    log = (path.parent / f'{run["label"]}.daemon.log').read_text(encoding='utf-8', errors='replace')
    trace = read(path.parent / f'{run["label"]}.trace.json')
    numeric = {key: run[key] for key in ('load_count', 'tags', 'ps', 'unloads', 'chats', 'commit_count',
               'wall_ns', 'first_commit_ns', 'last_commit_ns', 'cue_per_second', 'tok_per_second')}
    numeric['version_lookups'] = sum(item['endpoint'] == '/api/version' for item in run['requests'])
    cached = [reply.get('prompt_eval_cached_count', 0) for reply in responses]
    counters = trace.get('counters', {})
    context_capacity = [item['options']['num_ctx'] for item in details]
    reserved = [(item['options']['num_ctx'] - item['options']['num_predict'] - reply['prompt_eval_count'])
                for item, reply in zip(details, responses) if 'prompt_eval_count' in reply]
    cold_model = not bool(run['model_before'])
    return dict(**numeric, retry_or_fallback_counters={k:v for k,v in counters.items()
                    if ('retry' in k or 'fallback' in k) and ('translation' in k or 'ollama' in k)},
                python_peak_rss_bytes=counters.get('cli.python_peak_working_set_bytes'),
                metadata_cache_hits=counters.get('translation.session_metadata_hit', 0),
                artifact_cache_hits=counters.get('translation.cached_cues', 0),
                gpu_peak_mib=max((item['used_mib'] for item in run['gpu']), default=None),
                gpu_pre_mib=next((item['used_mib'] for item in reversed(run['gpu'])
                                  if item['ns'] <= run['started_ns']), None),
                gpu_post_mib=next((item['used_mib'] for item in run['gpu']
                                   if item['ns'] >= run['ended_ns']), None),
                model_before=run['model_before'], model_after=run['model_after'],
                runner_launches=re.findall(r'msg="starting llama-server"[^\r\n]+', log),
                reloads=max(0, run['load_count']-int(cold_model)), contexts=context_capacity,
                effective_contexts=[int(val) for val in re.findall(r'n_slots = \d+, n_ctx_slot = (\d+)', log)],
                kv_buffer_mib=[float(val) for val in re.findall(r'CUDA\d+ KV buffer size =\s*([.\d]+) MiB', log)],
                prompt_tokens=spread([reply['prompt_eval_count'] for reply in responses if 'prompt_eval_count' in reply]),
                output_tokens=spread([reply['eval_count'] for reply in responses if 'eval_count' in reply]),
                generation_budget=spread([item['options']['num_predict'] for item in details]),
                minimum_token_headroom=min(reserved, default=None),
                cached_prompt_requests=sum(value > 0 for value in cached), cached_prompt_tokens=sum(cached),
                prompt_truncation_log_events=len(re.findall(r'truncated = 1\b', log)),
                output_length_stops=sum(reply.get('done_reason') == 'length' for reply in responses),
                response_errors=sum('error' in item for item in requests),
                timing=[{key: item.get(key) for key in ('wall_ns','load_duration','prompt_eval_duration','eval_duration')}
                        for item in requests],
                artifact_reopen=summary['results'][1] if len(summary['results']) > 1 else None,
                handoff=summary.get('handoff'),
                output=summary.get('output'))


def aggregate(runs):
    numeric = ('load_count','reloads','tags','ps','version_lookups','wall_ns','first_commit_ns','last_commit_ns',
               'cue_per_second','tok_per_second','gpu_peak_mib','python_peak_rss_bytes','cached_prompt_requests',
               'minimum_token_headroom', 'output_length_stops', 'prompt_truncation_log_events')
    result = {field: spread([row[field] for row in runs if row[field] is not None]) for field in numeric}
    timings = [timing for row in runs for timing in row['timing']]
    latency = [item['wall_ns'] for item in timings]
    result['chat_latency_ns'] = spread(latency)
    result['chat_p95_ns'] = statistics.quantiles(latency, n=20, method='inclusive')[-1] if len(latency) >= 20 else None
    for column in ('load_duration', 'prompt_eval_duration', 'eval_duration'):
        totals = [sum(item[column] or 0 for item in row['timing']) for row in runs]
        result[f'{column}_per_run_ns'] = spread(totals)
    return result


def corpus_summary(path):
    inputs = read(path / 'corpus-inputs.json')['inputs']
    replies = defaultdict(dict)
    for line in (path / 'corpus.jsonl').read_text(encoding='utf-8').splitlines():
        row = json.loads(line)
        replies[row['id']][row['variant']] = row
    pairs = []
    groups = defaultdict(list)
    for item in inputs:
        identifier = item['cue']['id']
        pair = replies[identifier]
        if set(pair) != {'cold', 'warm'}:
            continue
        if pair['cold']['wire_digest'] != pair['warm']['wire_digest']:
            raise ValueError(f'Unmatched request payload at {identifier}')
        text = {variant: row['response']['message']['content'] for variant, row in pair.items()}
        flags = {variant: list(row['flags']) for variant, row in pair.items()}
        for variant, value in text.items():
            sentences = [sentence.strip() for sentence in re.split(r'[.!?。！？]', normalize(value))
                         if len(sentence.split()) >= 4]
            if len(set(sentences)) < len(sentences):
                flags[variant].append('repetition:exact-sentence')
        for variant, row in pair.items():
            groups[variant].append(dict(row, flags=flags[variant]))
        pairs.append(dict(id=identifier, source=item['cue']['text'], reference=item['reference'],
                          context=item['neighbor'], output=text, flags=flags,
                          new_flags=sorted(set(flags['warm']) - set(flags['cold'])),
                          cleared_flags=sorted(set(flags['cold']) - set(flags['warm']))))
    report = {name: dict(n=len(rows), flagged=sum(bool(row['flags']) for row in rows),
                         flags_by_category=dict(Counter(flag.split(':')[0].removeprefix('en_').removeprefix('zh_')
                                                        for row in rows for flag in row['flags'])),
                         failures=sum(any(flag.startswith('generation:') for flag in row['flags']) for row in rows),
                         cold_start_requests=sum(not row['before'] for row in rows),
                         cached_prompt_requests=sum(row['response'].get('prompt_eval_cached_count', 0)>0 for row in rows),
                         latency_ns=spread([row['wall_ns'] for row in rows]),
                         p95_ns=statistics.quantiles([row['wall_ns'] for row in rows], n=20,
                                                     method='inclusive')[-1] if len(rows) >= 20 else None)
              for name, rows in groups.items()}
    return dict(corpus_paired=len(pairs), changed_text=sum(item['output']['cold'] != item['output']['warm'] for item in pairs),
                new_flags=sum(bool(item['new_flags']) for item in pairs), cleared_flags=sum(bool(item['cleared_flags']) for item in pairs),
                common_flags=sum(bool(set(item['flags']['cold']) & set(item['flags']['warm'])) for item in pairs),
                by_variant=report, pairs=pairs,
                peak_gpu_mib=max((item['used_mib'] for item in read(path/'corpus-gpu.json')),default=None))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    runs, groups = {}, defaultdict(list)
    for directory in ('reproduce', 'policy', 'handoff'):
        for path in sorted((args.root / directory).glob('*/summary.json')):
            key = path.parent.name
            summary = app_run(path)
            runs[key] = summary
            group = re.sub(r'^(mixed|main)-\d+-', r'\1-', key)
            groups[group].append(summary)
    context_summary = {name: aggregate(members) for name, members in groups.items()}
    corpus_path = args.root / 'corpus'
    corpus = corpus_summary(corpus_path) if (corpus_path / 'corpus-gpu.json').exists() else None
    (args.root/'summary.json').write_text(json.dumps(dict(groups=context_summary, runs=runs, corpus=corpus),
                                                   ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
