#!/usr/bin/env python3
"""SpaceSaving three-level minimum-memory search; serial, resumable.

Put beside evaluation/grid_spacesaving.py.  Writes only into
results/NEW_ZIPF_3LEVEL/SpaceSaving.  The historical 0.001 grids for
Zipf 1.5 and 3.0 are reused with full coverage checks.
"""
import argparse
import csv
import json
import math
import subprocess
import time
from collections import Counter
from pathlib import Path

import grid_spacesaving as base

ALPHAS = ('0.3', '0.5', '0.6', '0.9', '1.5', '2.1', '2.5', '3.0')
OLD_ALPHAS = ('1.5', '3.0')
PHIS = (0.0001, 0.0002, 0.0005, 0.001)
LEVELS = (0.50, 0.70, 0.95)
MAX_BYTES = 65536
DEST = base.ROOT / 'results' / 'NEW_ZIPF_3LEVEL' / 'SpaceSaving'
SUMMARY_FIELDS = ('dataset', 'phi', 'level', 'status', 'memory_bytes', 'memory_kb',
                  'k', 'precision', 'recall', 'tested_configs', 'max_memory_bytes')
DETAIL_FIELDS = ('dataset', 'memory_budget_kb', 'phi', 'seed', 'k', 'memory_bytes',
                 'memory_kb', 'total_records', 'threshold', 'true_hh',
                 'predicted_hh', 'correct_hh', 'precision', 'recall', 'f1',
                 'aae', 'are', 'insert_mpps', 'hh_query_ms')


def memory_bytes(k):
    # Identical to original evaluation/grid_spacesaving.py.
    slots = 10 + (4 * k // 3)
    return 24 + 32 + 32 * k + 32 * k + 16 * slots


def max_k_under(budget):
    k = 1
    while memory_bytes(k + 1) <= budget:
        k += 1
    return k

MAX_K = max_k_under(MAX_BYTES)
TASKS = tuple((alpha, phi) for alpha in ALPHAS for phi in PHIS
              if not (alpha in OLD_ALPHAS and phi == 0.001))


def path_for(alpha, phi):
    return DEST / f'SpaceSaving_Zipf_{alpha}_phi{phi:.4f}_seed13.csv'


def marker_for(alpha, phi):
    return DEST / f'.done_Zipf_{alpha}_phi{phi:.4f}'


def read_rows(file, *, optional=False):
    if not file.is_file():
        if optional:
            return {}
        raise FileNotFoundError(file)
    out = {}
    with file.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        if not set(DETAIL_FIELDS).issubset(reader.fieldnames or ()):
            raise RuntimeError(f'Unexpected detailed CSV header: {file}')
        for row in reader:
            if not row.get('k'):
                continue
            k = int(row['k'])
            if k in out or not (1 <= k <= MAX_K):
                raise RuntimeError(f'Duplicate/invalid k={k}: {file}')
            if int(row['memory_bytes']) != memory_bytes(k):
                raise RuntimeError(f'Memory model changed for k={k}: {file}')
            if not row.get('precision') or not row.get('recall'):
                raise RuntimeError(f'Incomplete precision/recall k={k}: {file}')
            out[k] = row
    return out


def read_historical(alpha):
    """Old 0.001 files contain duplicate k across 16/32/64 KB budgets."""
    out = {}
    folder = base.ROOT / 'results' / 'SpaceSaving' / 'Grid'
    for budget in (16, 32, 64):
        filename = folder / f'GRID_SS_Zipf_{alpha}_{budget}KB_phi0.001_results.csv'
        if not filename.is_file():
            raise FileNotFoundError(filename)
        rows = {}
        with filename.open(newline='', encoding='utf-8-sig') as stream:
            reader = csv.DictReader(stream)
            required = {'k', 'memory_kb', 'precision', 'recall'}
            if not required.issubset(reader.fieldnames or ()):
                raise RuntimeError(f'Old CSV missing expected columns: {filename}')
            for row in reader:
                k = int(row['k'])
                if k in rows:
                    raise RuntimeError(f'Old CSV duplicate k={k}: {filename}')
                if abs(float(row['memory_kb']) - memory_bytes(k) / 1024) > 0.0011:
                    raise RuntimeError(f'Old/new memory mismatch: {filename} k={k}')
                rows[k] = {'k': k, 'memory_bytes': memory_bytes(k),
                           'precision': row['precision'], 'recall': row['recall']}
        expected = max_k_under(budget * 1024)
        if set(rows) != set(range(1, expected + 1)):
            raise RuntimeError(f'Historical grid incomplete: {filename} ({len(rows)} / {expected})')
        for k, row in rows.items():
            if k in out:
                if out[k]['precision'] != row['precision'] or out[k]['recall'] != row['recall']:
                    raise RuntimeError(f'Conflicting old CSV values for k={k}: {filename}')
            else:
                out[k] = row
    return out


def winners(rows):
    result = {}
    for level in LEVELS:
        selected = [r for r in rows.values()
                    if float(r['precision']) >= level and float(r['recall']) >= level
                    and 0 < int(r['memory_bytes']) <= MAX_BYTES]
        if selected:
            result[level] = min(selected,
                                key=lambda r: (int(r['memory_bytes']), int(r['k'])))
    return result


def append(file, row):
    fresh = not file.is_file() or file.stat().st_size == 0
    with file.open('a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=DETAIL_FIELDS)
        if fresh:
            writer.writeheader()
        writer.writerow(row)
        f.flush()


def ground_truth(path):
    counts = Counter()
    size = path.stat().st_size
    if size != 26_000_000:
        raise RuntimeError(f'Wrong input size {size}, expected 26,000,000: {path}')
    total = 0
    with path.open('rb') as f:
        while chunk := f.read(13 * 100_000):
            if len(chunk) % 13:
                raise RuntimeError(f'Incomplete 13-byte record: {path}')
            for i in range(0, len(chunk), 13):
                counts[int.from_bytes(chunk[i:i+4], 'little')] += 1
                total += 1
    if total != 2_000_000:
        raise RuntimeError(f'Unexpected record count {total}: {path}')
    return counts, total


def run_one(data, counts, total, true_hh, phi, k):
    threshold = math.ceil(total * phi)
    cmd = [str(base.EXE), str(data), '1', str(k), str(k), str(threshold)]
    completed = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=300, check=True)
    perf = {}
    for line in completed.stderr.splitlines():
        for tag, name in (('INSERT_MPPS=', 'insert_mpps'),
                          ('HH_QUERY_MS=', 'hh_query_ms')):
            if line.startswith(tag):
                perf[name] = float(line.split('=', 1)[1])
    if len(perf) != 2:
        raise RuntimeError(f'Runner missing timing fields: {completed.stderr[-2000:]}')
    predicted = {}
    for line in completed.stdout.splitlines():
        fields = line.split()
        if len(fields) != 3:
            continue
        try:
            key, freq, error = map(int, fields)
        except ValueError:
            continue
        if freq >= threshold:
            predicted[key] = freq
    correct_keys = true_hh.intersection(predicted)
    correct = len(correct_keys)
    precision = correct / len(predicted) if predicted else 0.0
    recall = correct / len(true_hh) if true_hh else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    aae = (sum(abs(predicted[key] - counts[key]) for key in correct_keys) / correct
           if correct else '')
    are = (sum(abs(predicted[key] - counts[key]) / counts[key]
               for key in correct_keys) / correct if correct else '')
    return dict(dataset=data.stem.replace('zipf_', 'Zipf_').replace('_2m',''),
                memory_budget_kb=64, phi=f'{phi:.4f}', seed=13, k=k,
                memory_bytes=memory_bytes(k), memory_kb=f'{memory_bytes(k)/1024:.6f}',
                total_records=total, threshold=threshold, true_hh=len(true_hh),
                predicted_hh=len(predicted), correct_hh=correct,
                precision=precision, recall=recall, f1=f1,
                aae=aae, are=are, **perf)


def export_summary():
    records = []
    for alpha in ALPHAS:
        for phi in PHIS:
            dataset = f'Zipf_{alpha}'
            if alpha in OLD_ALPHAS and phi == 0.001:
                rows = read_historical(alpha)
                true_count = -1  # Old CSV does not include true_hh.
            else:
                if not marker_for(alpha, phi).is_file():
                    continue
                rows = read_rows(path_for(alpha, phi))
                true_count = int(next(iter(rows.values()))['true_hh']) if rows else 0
            wins = winners(rows) if true_count else {}
            for level in LEVELS:
                best = wins.get(level)
                records.append(dict(dataset=dataset, phi=f'{phi:.4f}', level=level,
                    status='NO_TRUE_HH' if true_count == 0 else ('FOUND' if best else 'NOT_FOUND_WITHIN_64KB'),
                    memory_bytes=best['memory_bytes'] if best else '',
                    memory_kb=f"{int(best['memory_bytes'])/1024:.6f}" if best else '',
                    k=best['k'] if best else '', precision=best['precision'] if best else '',
                    recall=best['recall'] if best else '', tested_configs=len(rows),
                    max_memory_bytes=MAX_BYTES))
    file = DEST / 'SpaceSaving_three_levels_summary.csv'
    tmp = file.with_suffix('.csv.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(records)
    tmp.replace(file)
    return len(records)


def write_progress(**kwargs):
    # Progress JSON disabled; monitor reads experiment CSV directly.
    return


def main():
    ap = argparse.ArgumentParser(description='SpaceSaving three-level serial/resumable HH search')
    ap.add_argument('--max-new', type=int, default=0,
                    help='Smoke test: stop after N NEW parameter trials; 0 means unlimited')
    ap.add_argument('--alphas', default=','.join(ALPHAS),
                    help='Run only selected comma-separated alpha values')
    args = ap.parse_args()
    requested = tuple(s.strip() for s in args.alphas.split(','))
    if args.max_new < 0 or not requested or len(set(requested)) != len(requested) or any(a not in ALPHAS for a in requested):
        ap.error('Invalid --max-new or --alphas; choose from '+','.join(ALPHAS))
    if not base.EXE.is_file():
        raise FileNotFoundError(f'SpaceSaving EXE not found: {base.EXE}')
    if MAX_K != 765:
        raise RuntimeError(f'Memory model changed: expected max k=765, got {MAX_K}')
    DEST.mkdir(parents=True, exist_ok=True)
    # Validate historical grids before beginning potentially long new experiments.
    for alpha in OLD_ALPHAS:
        read_historical(alpha)
    summary_count = export_summary()
    started = time.monotonic()
    fresh = 0
    done = sum(marker_for(a, p).is_file() for a, p in TASKS)
    write_progress(status='RUNNING', done=done, note=f'Existing summary rows: {summary_count}')
    print(f'[START] SpaceSaving max_k={MAX_K}, new_groups={len(TASKS)}, completed={done}, summary_rows={summary_count}', flush=True)
    try:
        for alpha in requested:
            data = base.ROOT / 'datasets' / 'converted' / f'zipf_{alpha}_2m.dat'
            if not data.is_file():
                raise FileNotFoundError(data)
            if alpha in OLD_ALPHAS and all(marker_for(alpha, phi).is_file() for phi in PHIS if phi != 0.001):
                print(f'[REUSE/COMPLETED] Zipf {alpha}', flush=True)
                continue
            counts, total = ground_truth(data)
            for phi in PHIS:
                if alpha in OLD_ALPHAS and phi == 0.001:
                    print(f'[REUSE OLD] Zipf_{alpha} phi=0.001', flush=True)
                    continue
                marker = marker_for(alpha, phi)
                if marker.is_file():
                    print(f'[SKIP DONE] Zipf_{alpha} phi={phi:.4f}', flush=True)
                    continue
                file = path_for(alpha, phi)
                rows = read_rows(file, optional=True)
                true_hh = {key for key, freq in counts.items() if freq >= math.ceil(total * phi)}
                for row in rows.values():
                    if int(row['total_records']) != total or int(row['true_hh']) != len(true_hh):
                        raise RuntimeError(f'Data/ground-truth mismatch in resume file: {file}')
                if not true_hh:
                    if not file.exists():
                        with file.open('w', newline='', encoding='utf-8') as f:
                            csv.DictWriter(f, fieldnames=DETAIL_FIELDS).writeheader()
                    marker.write_text('NO_TRUE_HH\n', encoding='utf-8')
                    done += 1
                    export_summary()
                    write_progress(status='RUNNING', current=f'Zipf_{alpha}', current_phi=phi,
                                   done=done, fresh=fresh, elapsed=time.monotonic()-started,
                                   note='NO_TRUE_HH')
                    print(f'[NO TRUE HH] Zipf_{alpha} phi={phi:.4f}', flush=True)
                    continue
                wins = winners(rows)
                for k in range(1, MAX_K + 1):
                    if 0.95 in wins and int(wins[0.95]['k']) <= k:
                        break
                    if k in rows:
                        continue
                    row = run_one(data, counts, total, true_hh, phi, k)
                    if int(row['memory_bytes']) > MAX_BYTES:
                        raise RuntimeError(f'Over 64KB: {row}')
                    append(file, row)
                    rows[k] = {name: str(value) for name, value in row.items()}
                    fresh += 1
                    wins = winners(rows)
                    if fresh <= 4 or fresh % 20 == 0 or 0.95 in wins:
                        print(f'[PROGRESS] Zipf_{alpha} phi={phi:.4f} k={k}/{MAX_K} '
                              f'new={fresh} levels={sorted(wins)}', flush=True)
                    write_progress(status='RUNNING', current=f'Zipf_{alpha}', current_phi=phi,
                                   current_k=k, done=done, fresh=fresh,
                                   elapsed=time.monotonic()-started)
                    if args.max_new and fresh >= args.max_new:
                        write_progress(status='SMOKE_STOP', current=f'Zipf_{alpha}', current_phi=phi,
                                       current_k=k, done=done, fresh=fresh,
                                       elapsed=time.monotonic()-started,
                                       note='Rerun without --max-new to resume')
                        print(f'[SMOKE STOP] New trials={fresh}; rerun without --max-new to resume.', flush=True)
                        return
                marker.write_text(f'DONE configs={len(rows)}\n', encoding='utf-8')
                done += 1
                count = export_summary()
                write_progress(status='RUNNING', current=f'Zipf_{alpha}', current_phi=phi,
                               current_k=0, done=done, fresh=fresh,
                               elapsed=time.monotonic()-started, note=f'Summary rows={count}')
                print(f'[DONE] Zipf_{alpha} phi={phi:.4f} tested={len(rows)} summary_rows={count}', flush=True)
        count = export_summary()
        state = 'FINISHED' if done == len(TASKS) else 'PARTIAL'
        write_progress(status=state, done=done, fresh=fresh,
                       elapsed=time.monotonic()-started, note=f'Summary rows={count}')
        print(f'[{state}] SpaceSaving summary_rows={count}, new_trials={fresh}', flush=True)
    except Exception as e:
        write_progress(status='ERROR', current=None, done=done, fresh=fresh,
                       elapsed=time.monotonic()-started, note=str(e))
        raise


if __name__ == '__main__':
    main()
