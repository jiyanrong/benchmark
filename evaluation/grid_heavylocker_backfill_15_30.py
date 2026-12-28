#!/usr/bin/env python3
"""Serial, resumable three-level HH memory search for HeavyLocker.

Place beside grid_heavylocker.py.  Keeps old CSV untouched.
"""
import argparse
import csv
import math
import time
from pathlib import Path

import grid_heavylocker as base

ALPHAS = ('1.5', '3.0')
PHIS = (0.0001, 0.0002, 0.0005)
LEVELS = (0.50, 0.70, 0.95)
BUDGET_BYTES = 64 * 1024
DEST = base.ROOT / 'results' / 'NEW_ZIPF_3LEVEL' / 'HeavyLocker'
HEADER = base.FIELDS
SUMMARY_HEADER = ('dataset', 'phi', 'level', 'status', 'memory_bytes', 'memory_kb',
                  'bucket_num', 'precision', 'recall', 'tested_configs', 'max_memory_bytes')


def result_file(dataset, phi):
    return DEST / f'HeavyLocker_{dataset}_phi{phi:.4f}_seed13.csv'


def read_existing(path):
    if not path.exists():
        return {}
    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        if list(reader.fieldnames or []) != HEADER:
            raise RuntimeError(f'CSV header mismatch: {path}')
        rows = {}
        for row in reader:
            bucket = int(row['bucket_num'])
            if bucket in rows:
                raise RuntimeError(f'Duplicate bucket {bucket} in {path}')
            if not row.get('memory_bytes') or not row.get('precision') or not row.get('recall'):
                raise RuntimeError(f'Incomplete record bucket {bucket} in {path}')
            rows[bucket] = row
        return rows


def append_row(path, row):
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open('a', newline='', encoding='utf-8') as f:
        wr = csv.DictWriter(f, fieldnames=HEADER)
        if is_new:
            wr.writeheader()
        wr.writerow(row)
        f.flush()


def calculate_winners(rows):
    winners = {}
    for level in LEVELS:
        valid = [r for r in rows.values()
                 if float(r['precision']) >= level and float(r['recall']) >= level]
        if valid:
            winners[level] = min(valid, key=lambda r: (int(r['memory_bytes']), int(r['bucket_num'])))
    return winners


def export_summary(records):
    """Upsert this run's combinations, preserving the existing 72+ rows."""
    target = DEST / 'HeavyLocker_three_levels_summary.csv'
    merged = {}
    if target.exists():
        with target.open(newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            if list(reader.fieldnames or []) != list(SUMMARY_HEADER):
                raise RuntimeError(f'Summary header mismatch: {target}')
            for row in reader:
                key = (row['dataset'], float(row['phi']), float(row['level']))
                if key in merged:
                    raise RuntimeError(f'Duplicate summary key: {key}')
                merged[key] = row
    for row in records:
        key = (row['dataset'], float(row['phi']), float(row['level']))
        merged[key] = row
    tmp = target.with_suffix('.csv.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_HEADER)
        writer.writeheader()
        writer.writerows(merged.values())
    tmp.replace(target)


def main():
    p = argparse.ArgumentParser(description='Serial HeavyLocker HH 3-level memory search')
    p.add_argument('--max-new', type=int, default=0, help='For smoke test: max newly measured configurations, 0=unlimited')
    p.add_argument('--alphas', default=','.join(ALPHAS), help='Comma-separated subset of the two historical alpha values')
    args = p.parse_args()
    if args.max_new < 0:
        p.error('--max-new must be >= 0')
    alphas = tuple(a.strip() for a in args.alphas.split(','))
    if not alphas or any(a not in ALPHAS for a in alphas):
        p.error('alphas must be selected from ' + ','.join(ALPHAS))
    if not base.EXE.is_file():
        raise FileNotFoundError(f'HeavyLocker executable missing: {base.EXE}')
    DEST.mkdir(parents=True, exist_ok=True)
    # Do not claim full grid if the 64-KiB max cannot be reached.
    max_buckets = base.max_buckets(64)
    print(f'[START] alphas={alphas} phis={PHIS} levels={LEVELS} max_buckets={max_buckets}', flush=True)
    fresh = 0
    started = time.monotonic()
    summary = []
    for alpha in alphas:
        dataset = 'Zipf_' + alpha
        path = base.ROOT / 'datasets' / 'converted' / f'zipf_{alpha}_2m.dat'
        if not path.is_file() or path.stat().st_size != 26_000_000:
            raise RuntimeError(f'Missing or wrong-size input dataset: {path}')
        truth, total = base.load_ground_truth(path)
        if total != 2_000_000:
            raise RuntimeError(f'Unexpected record count: {path}, {total}')
        for phi in PHIS:
            ntruth = sum(v >= math.ceil(total * phi) for v in truth.values())
            outfile = result_file(dataset, phi)
            rows = read_existing(outfile)
            if ntruth == 0:
                print(f'[NO TRUE HH] {dataset} phi={phi}; excluded from P/R ranking', flush=True)
                for level in LEVELS:
                    summary.append(dict(dataset=dataset, phi=phi, level=level, status='NO_TRUE_HH',
                                        memory_bytes='', memory_kb='', bucket_num='', precision='', recall='',
                                        tested_configs=len(rows), max_memory_bytes=BUDGET_BYTES))
                export_summary(summary)
                continue
            # Important: continue from smallest unmeasured bucket, not largest budget.
            winners = calculate_winners(rows)
            for bucket in range(1, max_buckets + 1):
                # The bucket size and overhead are monotone in this runner.
                if 0.95 in winners and int(winners[0.95]['bucket_num']) <= bucket:
                    break
                if bucket in rows:
                    continue
                row = base.run_trial(path, truth, total, dataset, 64, phi, bucket)
                if int(row['memory_bytes']) > BUDGET_BYTES:
                    raise RuntimeError(f'Out of 64 KiB: {row}')
                append_row(outfile, row)
                rows[bucket] = row
                fresh += 1
                winners = calculate_winners(rows)
                if fresh <= 5 or fresh % 10 == 0 or 0.95 in winners:
                    elapsed = max(time.monotonic() - started, 0.001)
                    print(f'[PROGRESS] {dataset} phi={phi:.4f} bucket={bucket}/{max_buckets} '
                          f'new={fresh} rate={fresh/elapsed:.2f} trial/s '
                          f'winners={sorted(winners)}', flush=True)
                if args.max_new and fresh >= args.max_new:
                    print(f'[SMOKE STOP] {fresh} new trials; rerun without --max-new to resume', flush=True)
                    return
            winners = calculate_winners(rows)
            for level in LEVELS:
                r = winners.get(level)
                summary.append(dict(dataset=dataset, phi=phi, level=level,
                                    status='FOUND' if r else 'NOT_FOUND_WITHIN_64KB',
                                    memory_bytes=r['memory_bytes'] if r else '',
                                    memory_kb=f"{int(r['memory_bytes'])/1024:.6f}" if r else '',
                                    bucket_num=r['bucket_num'] if r else '',
                                    precision=r['precision'] if r else '',
                                    recall=r['recall'] if r else '',
                                    tested_configs=len(rows), max_memory_bytes=BUDGET_BYTES))
            export_summary(summary)
            print(f'[DONE] {dataset} phi={phi:.4f} levels={sorted(winners)}', flush=True)
    print('[FINISHED] HeavyLocker serial search completed.', flush=True)

if __name__ == '__main__':
    main()
