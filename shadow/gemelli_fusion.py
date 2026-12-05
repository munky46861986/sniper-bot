#!/usr/bin/env python3
"""Independent, read-only shadow evaluation. No forecasts, messages or wagers."""
import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

START = '2026-12-05#164'
LIMIT = 1000
RULES = {'A_QUANTITA': (50, 80), 'B_PRECISIONE': (80, 50)}
P0 = 20 * 19 / (90 * 89)
VERSION = 'GEMELLI_FUSION_SHADOW_V1'


def next_key(key):
    day, n = key.split('#')
    n = int(n)
    if n == 288:
        return f'{date.fromisoformat(day) + timedelta(days=1)}#001'
    return f'{day}#{n+1:03d}'


def valid_base(numbers):
    return (isinstance(numbers, list) and len(numbers) == 20
            and all(type(n) is int and 1 <= n <= 90 for n in numbers)
            and len(set(numbers)) == 20)


def valid_forecast(f, key):
    try:
        sent = datetime.fromisoformat(f['sent_at'])
        due = datetime.fromisoformat(f['due_at'])
        return (f.get('key') == key and f.get('status') == 'SCORED_PREANNOUNCED'
                and sent.tzinfo is not None and due.tzinfo is not None
                and sent < due and valid_base(f.get('base')))
    except (TypeError, KeyError, ValueError, AttributeError):
        return False


def analyze(source, prior=None):
    if prior and (prior.get('version') != VERSION or prior.get('start') != START):
        raise ValueError('Incompatible shadow state')
    records = dict((prior or {}).get('records', {}))
    history = {f"{d['day']}#{int(d['draw']):03d}": set(d['base'])
               for d in source['history'] if valid_base(d.get('base'))}
    v2, v3 = (source[k]['forecasts'] for k in ('gemello_v2', 'gemello_v3'))
    for key in sorted(history):
        if key < START or (key not in records and len(records) >= LIMIT):
            continue
        p, q = v2.get(key), v3.get(key)
        if not (valid_forecast(p, key) and valid_forecast(q, key)):
            continue
        window = []
        k = key
        for _ in range(5):
            if k not in history:
                break
            window.append(history[k])
            k = next_key(k)
        rec = records.setdefault(key, {})
        for name, (lo2, lo3) in RULES.items():
            left = [n for n in p['base'] if lo2 <= n < lo2 + 10]
            right = [n for n in q['base'] if lo3 <= n < lo3 + 10]
            pairs = {(x, y) for x in left for y in right}
            method = rec.setdefault(name, {'pairs': len(pairs), 'hits': []})
            if method['pairs'] != len(pairs):
                raise ValueError('Historical forecast changed')
            seen = set()
            for i, actual in enumerate(window):
                seen.update((x, y) for x, y in pairs if x in actual and y in actual)
                if i < len(method['hits']):
                    if method['hits'][i] != len(seen):
                        raise ValueError('Historical result changed')
                else:
                    method['hits'].append(len(seen))
    summary = {}
    for name in RULES:
        summary[name] = {}
        for i in range(5):
            sample = [r[name] for r in records.values() if len(r[name]['hits']) > i]
            pairs = sum(r['pairs'] for r in sample)
            hits = sum(r['hits'][i] for r in sample)
            summary[name][f'H{i+1}'] = {
                'completed_draws': len(sample), 'eligible_draws': sum(r['pairs'] > 0 for r in sample),
                'pairs': pairs, 'pairs_hit': hits,
                'draws_with_hit': sum(r['hits'][i] > 0 for r in sample),
                'hit_pct': round(100 * hits / pairs, 4) if pairs else None,
                'random_reference_pct': round(100 * (1-(1-P0)**(i+1)), 4),
            }
    return {'version': VERSION, 'mode': 'SHADOW_ONLY_NO_WAGERS', 'start': START,
            'limit': LIMIT, 'source_latest': source.get('latest'),
            'source_checked_at': source.get('checked_at'), 'rules': RULES,
            'evaluated_draws': len(records), 'summary': summary, 'records': records}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('source', type=Path)
    ap.add_argument('report', type=Path)
    args = ap.parse_args()
    prior = json.loads(args.report.read_text()) if args.report.exists() else None
    result = analyze(json.loads(args.source.read_text()), prior)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.report.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    tmp.replace(args.report)
    print(json.dumps({k: v for k, v in result.items() if k != 'records'}, indent=2))


if __name__ == '__main__':
    main()
