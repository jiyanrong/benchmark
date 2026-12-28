#!/usr/bin/env python3
"""WavingSketch: serial, resumable three-precision HH minimum-memory search.

Place in HH_Comparison/evaluation/ next to grid_waving.py and grid_elastic.py.
Outputs only to results/NEW_ZIPF_3LEVEL/WavingSketch, never overwrites old Grid.
"""
import argparse
import csv
import math
import time
from pathlib import Path

import grid_waving as base

NEW_ALPHAS = ('0.3', '0.5', '0.6', '0.9', '2.1', '2.5')
OLD_ALPHAS = ('1.5', '3.0')
ALPHAS = ('0.3', '0.5', '0.6', '0.9', '1.5', '2.1', '2.5', '3.0')
PHIS = (0.0001, 0.0002, 0.0005, 0.001)
LEVELS = (0.50, 0.70, 0.95)
MAX_BUCKETS = base.MAX_BUCKETS[64]
BUDGET_BYTES = 64 * 1024
DEST = base.ROOT / 'results' / 'NEW_ZIPF_3LEVEL' / 'WavingSketch'
FIELDS = base.FIELDS
SUMMARY_FIELDS = ('dataset', 'phi', 'level', 'status', 'memory_bytes', 'memory_kb',
                  'bucket_num', 'precision', 'recall', 'tested_configs', 'max_memory_bytes')


def target_file(dataset, phi):
    return DEST / f'WavingSketch_{dataset}_phi{phi:.4f}_seed13.csv'


def load_rows(file, *, optional=False):
    if not file.exists():
        if optional:
            return {}
        raise FileNotFoundError(file)
    with file.open(newline='', encoding='utf-8-sig') as stream:
        rd = csv.DictReader(stream)
        needed = {'bucket_num', 'memory_bytes', 'precision', 'recall', 'total_records', 'true_hh'}
        if not needed.issubset(rd.fieldnames or ()):
            raise RuntimeError(f'Invalid CSV columns: {file}')
        result = {}
        for row in rd:
            if not row.get('bucket_num'):
                continue
            b = int(row['bucket_num'])
            if b in result:
                raise RuntimeError(f'Duplicate bucket={b}: {file}')
            for col in needed - {'bucket_num'}:
                if not row.get(col):
                    raise RuntimeError(f'Incomplete {col} in bucket={b}: {file}')
            if int(row['memory_bytes']) <= 0:
                raise RuntimeError(f'Invalid memory for bucket={b}: {file}')
            result[b] = row
        return result


def load_old_phi001(alpha):
    result = {}
    for kb in (16, 32, 64):
        file = base.ROOT / 'results' / 'WavingSketch' / 'Grid' / (
            f'GRID_WAVING_Zipf_{alpha}_{kb}KB_phi0.001_seed13_results.csv')
        rows = load_rows(file)
        expected = base.MAX_BUCKETS[kb]
        if len(rows) != expected or set(rows) != set(range(1, expected+1)):
            raise RuntimeError(f'Historical Waving grid incomplete: {file} '
                               f'({len(rows)}/{expected})')
        for bucket, row in rows.items():
            if bucket in result:
                prev = result[bucket]
                # Same sketch parameter may have been rerun under a different budget.
                # Keep smaller-budget row after validating reported memory consistency.
                if int(prev['memory_bytes']) != int(row['memory_bytes']):
                    raise RuntimeError(f'Conflicting historical memory bucket={bucket}: {file}')
            else:
                result[bucket] = row
    return result


def winners(rows):
    best = {}
    for level in LEVELS:
        valid = [r for r in rows.values()
                 if float(r['precision']) >= level and float(r['recall']) >= level
                 and 0 < int(r['memory_bytes']) <= BUDGET_BYTES]
        if valid:
            best[level] = min(valid, key=lambda r: (int(r['memory_bytes']), int(r['bucket_num'])))
    return best


def append_row(file, row):
    new_file = not file.exists() or file.stat().st_size == 0
    with file.open('a', newline='', encoding='utf-8') as f:
        wr = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            wr.writeheader()
        wr.writerow(row)
        f.flush()


def assemble_summary():
    """Rebuild only from completed groups, including old phi=0.001 grid."""
    records = []
    for alpha in ALPHAS:
        for phi in PHIS:
            dataset = f'Zipf_{alpha}'
            if alpha in OLD_ALPHAS and phi == 0.001:
                rows = load_old_phi001(alpha)
            else:
                path = target_file(dataset, phi)
                if not path.exists():
                    continue
                rows = load_rows(path)
            # A group is considered finished only when its marker exists.
            marker = DEST / f'.done_{dataset}_phi{phi:.4f}'
            if not (alpha in OLD_ALPHAS and phi == 0.001) and not marker.is_file():
                continue
            ntruth = int(next(iter(rows.values()))['true_hh']) if rows else 0
            stat = 'NO_TRUE_HH' if ntruth == 0 else None
            wins = winners(rows) if ntruth else {}
            for level in LEVELS:
                r = wins.get(level)
                records.append(dict(dataset=dataset, phi=f'{phi:.4f}', level=level,
                    status=stat or ('FOUND' if r else 'NOT_FOUND_WITHIN_64KB'),
                    memory_bytes=r['memory_bytes'] if r else '',
                    memory_kb=f"{int(r['memory_bytes'])/1024:.6f}" if r else '',
                    bucket_num=r['bucket_num'] if r else '',
                    precision=r['precision'] if r else '', recall=r['recall'] if r else '',
                    tested_configs=len(rows), max_memory_bytes=BUDGET_BYTES))
    dest = DEST / 'WavingSketch_three_levels_summary.csv'
    tmp = dest.with_suffix('.csv.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        wr = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        wr.writeheader()
        wr.writerows(records)
    tmp.replace(dest)
    return len(records)


def main():
    p = argparse.ArgumentParser(description='WavingSketch serial minimum-memory search (3 levels)')
    p.add_argument('--max-new', type=int, default=0,
                   help='Smoke test: max new configurations before stopping; 0=unlimited')
    p.add_argument('--alphas', default=','.join(ALPHAS),
                   help='Comma-separated subset of the 8 formal alpha values')
    args = p.parse_args()
    if args.max_new < 0:
        p.error('--max-new must be nonnegative')
    requested = tuple(x.strip() for x in args.alphas.split(','))
    if not requested or len(set(requested)) != len(requested) or any(a not in ALPHAS for a in requested):
        p.error('Choose distinct alphas from: ' + ','.join(ALPHAS))
    if not base.EXE.is_file():
        raise FileNotFoundError(f'WavingSketch runner missing: {base.EXE}')
    DEST.mkdir(parents=True, exist_ok=True)
    fresh, start = 0, time.monotonic()
    print(f'[START] alphas={requested} phis={PHIS} levels={LEVELS} max_buckets={MAX_BUCKETS}', flush=True)

    for alpha in requested:
        dataset = 'Zipf_' + alpha
        path = base.ROOT / 'datasets' / 'converted' / f'zipf_{alpha}_2m.dat'
        if not path.is_file() or path.stat().st_size != 26_000_000:
            raise RuntimeError(f'Missing or wrong-size dataset: {path}')
        for phi in PHIS:
            if alpha in OLD_ALPHAS and phi == 0.001:
                print(f'[REUSE OLD] {dataset} phi={phi}', flush=True)
                assemble_summary()
                continue
            dest = target_file(dataset, phi)
            marker = DEST / f'.done_{dataset}_phi{phi:.4f}'
            if marker.is_file():
                print(f'[SKIP DONE] {dataset} phi={phi}', flush=True)
                continue
            counts, total, threshold, true_hh = base.calculate_ground_truth(path, phi)
            if total != 2_000_000 or threshold != math.ceil(total * phi):
                raise RuntimeError(f'Invalid ground-truth: {dataset}, {phi}, total={total}, threshold={threshold}')
            rows = load_rows(dest, optional=True)
            for row in rows.values():
                if int(row['total_records']) != total or int(row['true_hh']) != len(true_hh):
                    raise RuntimeError(f'Historical row incompatible with dataset: {dest}')
            if len(true_hh) == 0:
                # Deliberately run no trials: precision/recall undefined for this workload.
                if not dest.exists():
                    with dest.open('w', newline='', encoding='utf-8') as f:
                        csv.DictWriter(f, fieldnames=FIELDS).writeheader()
                marker.write_text('NO_TRUE_HH\n', encoding='utf-8')
                print(f'[NO TRUE HH] {dataset} phi={phi}', flush=True)
                assemble_summary()
                continue
            wins = winners(rows)
            for bucket in range(1, MAX_BUCKETS + 1):
                # If high precision has been found at or below current bucket,
                # all smaller buckets have already been checked.
                if 0.95 in wins and int(wins[0.95]['bucket_num']) <= bucket:
                    break
                if bucket in rows:
                    continue
                estimated, perf = base.run_waving(path, threshold, bucket)
                if int(perf['memory_bytes']) > BUDGET_BYTES:
                    raise RuntimeError(f'Memory cap violated for {dataset}, bucket={bucket}')
                if int(perf['total_records']) != total:
                    raise RuntimeError(f'Wrong record count for {dataset}, bucket={bucket}')
                metrics = base.calculate_metrics(estimated, counts, true_hh)
                row = dict(dataset=dataset, memory_kb=64, phi=phi, seed=base.SEED,
                    bucket_num=bucket, memory_bytes=perf['memory_bytes'], total_records=total,
                    true_hh=len(true_hh), predicted_hh=len(estimated),
                    correct_hh=len(set(estimated).intersection(true_hh)),
                    precision=metrics['precision'], recall=metrics['recall'], f1=metrics['f1'],
                    aae=metrics['aae'], are=metrics['are'],
                    insert_mpps=perf['insert_mpps'], hh_query_ms=perf['hh_query_ms'])
                append_row(dest, row)
                rows[bucket] = {k: str(v) for k, v in row.items()}
                fresh += 1
                wins = winners(rows)
                if fresh <= 3 or fresh % 20 == 0 or 0.95 in wins:
                    elapsed = max(time.monotonic() - start, .001)
                    print(f'[PROGRESS] {dataset} phi={phi:.4f} bucket={bucket}/{MAX_BUCKETS} '
                          f'new={fresh} rate={fresh/elapsed:.2f}/s levels={sorted(wins)}', flush=True)
                if args.max_new and fresh >= args.max_new:
                    print(f'[SMOKE STOP] {fresh} new configs. Rerun without --max-new to resume.', flush=True)
                    return
            # Since no trial was skipped below the winning bucket, a found high-precision
            # result is the minimum within the enumerated bucket-only search space.
            marker.write_text(f'DONE configs={len(rows)}\n', encoding='utf-8')
            summary_n = assemble_summary()
            print(f'[DONE] {dataset} phi={phi:.4f} configs={len(rows)} summary_rows={summary_n} levels={sorted(wins)}', flush=True)
    summary_n = assemble_summary()
    print(f'[FINISHED] WavingSketch complete. summary_rows={summary_n}, new_trials={fresh}', flush=True)

if __name__ == '__main__':
    main()
