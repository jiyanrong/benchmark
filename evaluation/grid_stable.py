#!/usr/bin/env python3
"""Batch-mode exhaustive StableSketch HH grid, compatible with existing SQLite runs.

One C++ subprocess per dataset/seed batch. C++ loads keys and ground truth once,
inserts once per (depth,width), queries for every requested phi.
Results are persisted in existing stable_full_grid.sqlite3 and exported unchanged.
"""
import argparse
import csv
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / 'algorithms' / 'stable sketch' / 'Stable-Sketch-main' / 'heavy-item-detection' / 'main_hitter_batch'
DATASET_ROOT = ROOT / 'datasets'
OUT = ROOT / 'results' / 'StableSketch'
FIELDS = ['algorithm', 'dataset', 'phi', 'memory_budget_kb', 'seed', 'depth', 'width',
          'memory_bytes', 'total_records', 'true_hh', 'predicted_hh', 'correct_hh',
          'precision', 'recall', 'f1', 'aae', 'are', 'insert_mpps', 'hh_query_ms', 'status', 'error']
METRICS = ['memory_bytes', 'total_records', 'true_hh', 'predicted_hh', 'correct_hh',
           'precision', 'recall', 'f1', 'aae', 'are', 'insert_mpps', 'hh_query_ms']
BASE_BYTES, DEPTH_BYTES, CELL_BYTES = 56, 24, 24


def comma_ints(s):
    try:
        vals = [int(x.strip()) for x in s.split(',')]
        assert vals and all(v > 0 for v in vals)
        return sorted(set(vals))
    except (AssertionError, ValueError) as e:
        raise argparse.ArgumentTypeError('expected comma separated positive integers') from e


def comma_phis(s):
    try:
        vals = [float(x.strip()) for x in s.split(',')]
        assert vals and all(math.isfinite(v) and 0 < v < 1 for v in vals)
        return sorted(set(vals))
    except (AssertionError, ValueError) as e:
        raise argparse.ArgumentTypeError('expected comma separated phi values from 0 to 1') from e


def mem_bytes(d, w):
    return BASE_BYTES + DEPTH_BYTES*d + CELL_BYTES*d*w


def max_depth(b):
    return max(0, (b-BASE_BYTES)//(DEPTH_BYTES+CELL_BYTES))


def max_width(b, d):
    return max(0, (b-BASE_BYTES-DEPTH_BYTES*d)//(CELL_BYTES*d))


def init_db(con):
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('''CREATE TABLE IF NOT EXISTS runs (
        dataset TEXT NOT NULL, phi TEXT NOT NULL, seed INTEGER NOT NULL,
        depth INTEGER NOT NULL, width INTEGER NOT NULL,
        memory_bytes TEXT, total_records TEXT, true_hh TEXT, predicted_hh TEXT,
        correct_hh TEXT, precision TEXT, recall TEXT, f1 TEXT, aae TEXT, are TEXT,
        insert_mpps TEXT, hh_query_ms TEXT, status TEXT NOT NULL, error TEXT,
        PRIMARY KEY (dataset, phi, seed, depth, width))''')
    con.commit()


def datasets_from_manifest(manifest, root, expected, parser):
    if not manifest.is_file():
        parser.error(f'dataset list not found: {manifest}')
    result = []
    for line in manifest.read_text(encoding='utf-8-sig').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):
            continue
        path=(Path(line) if Path(line).is_absolute() else root / line).resolve()
        if not path.is_file() or path.stat().st_size == 0 or path.stat().st_size % 13:
            parser.error(f'missing or invalid 13-byte dataset: {path}')
        result.append(path)
    if expected and len(result) != expected:
        parser.error(f'expected {expected} datasets, got {len(result)}')
    if len(result) != len(set(result)):
        parser.error('duplicate dataset paths')
    return result


def export_csv(con, datasets, phis, budgets, seeds, dest):
    selected=set(map(str,datasets))
    phik=set(f'{v:.6f}' for v in phis)
    seeds=set(seeds)
    temp=dest.with_suffix(dest.suffix+'.tmp')
    count=0
    with temp.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS)
        writer.writeheader()
        query='SELECT dataset,phi,seed,depth,width,'+','.join(METRICS)+',status,error FROM runs ORDER BY dataset,phi,seed,depth,width'
        for r in con.execute(query):
            keys=['dataset','phi','seed','depth','width']+METRICS+['status','error']
            item=dict(zip(keys,r))
            if item['dataset'] not in selected or item['phi'] not in phik or item['seed'] not in seeds:
                continue
            required=mem_bytes(item['depth'],item['width'])
            for kib in budgets:
                if required <= kib*1024:
                    row={k:(item.get(k) if item.get(k) is not None else '') for k in FIELDS}
                    row.update(algorithm='StableSketch',memory_budget_kb=kib)
                    writer.writerow(row)
                    count+=1
    temp.replace(dest)
    return count


def run_main(args, datasets, con):
    maxb = max(args.budgets)*1024
    phi_keys=[f'{v:.6f}' for v in args.phis]
    fmt_phis=','.join(phi_keys)
    new_rows=0
    new_configs=0
    stopped=False
    try:
        for dataset in datasets:
            for seed in args.seeds:
                # Fetch existing data ONCE per workload, avoiding millions of SQL queries.
                existing={}
                for p,d,w,st in con.execute(
                        'SELECT phi,depth,width,status FROM runs WHERE dataset=? AND seed=?',
                        (str(dataset),seed)):
                    if p in phi_keys and (not args.retry_errors or st in ('ok','no_true_hh')):
                        existing[(d,w,p)]=True
                job_count=0
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',suffix='.tsv',
                         prefix='stable_jobs_', delete=False) as f:
                    jobfile=Path(f.name)
                    for d in range(1,max_depth(maxb)+1):
                        for w in range(1,max_width(maxb,d)+1):
                            mask=sum(1<<i for i,p in enumerate(phi_keys) if (d,w,p) not in existing)
                            if mask:
                                f.write(f'{d}\t{w}\t{mask}\n')
                                job_count+=1
                                if args.max_runs and new_configs+job_count >= args.max_runs:
                                    break
                        if args.max_runs and new_configs+job_count >= args.max_runs:
                            break
                if job_count==0:
                    jobfile.unlink(missing_ok=True)
                    print(f'Skipped already completed: {dataset.name}, seed={seed}',flush=True)
                    continue
                print(f'Batch start: {dataset.name}, seed={seed}; {job_count:,} new configurations; file read once',flush=True)
                cmd=[str(args.runner.resolve()),str(dataset),str(jobfile),fmt_phis,str(seed)]
                p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
                seen=0
                try:
                    for line in p.stdout:
                        if not line.startswith('RESULT\t'):
                            continue
                        v=line.rstrip('\r\n').split('\t')
                        if len(v)!=17:
                            raise RuntimeError(f'malformed batch result: {line[:200]}')
                        # RESULT + depth,width,phi + 12 metrics + status.
                        _,d_s,w_s,phi_s,*tail=v
                        d,w=int(d_s),int(w_s)
                        phi=f'{float(phi_s):.6f}'
                        if phi not in phi_keys:
                            raise RuntimeError('unexpected phi from C++')
                        metric_values=tail[:len(METRICS)]
                        status=tail[len(METRICS)]
                        if len(metric_values)!=len(METRICS):
                            raise RuntimeError('missing metrics')
                        if int(metric_values[0]) != mem_bytes(d,w):
                            raise RuntimeError(f'memory mismatch d={d}, w={w}')
                        columns=['dataset','phi','seed','depth','width']+METRICS+['status','error']
                        vals=[str(dataset),phi,seed,d,w]+metric_values+[status,'']
                        sql='INSERT OR REPLACE INTO runs ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')'
                        con.execute(sql,vals)
                        new_rows+=1
                        seen+=1
                        # Flush each configuration (up to 3 threshold rows).\n
                        if new_rows % len(phi_keys) == 0:
                            con.commit()
                        if new_rows % 300 == 0:
                            print(f'  Saved {new_rows:,} new result rows; latest d={d}, w={w}, phi={phi}',flush=True)
                    con.commit()
                    ret=p.wait()
                    error=p.stderr.read().strip()
                    if ret:
                        print(f'Warning: batch exited with code {ret}, data saved so far. {error[-500:]}',flush=True)
                        raise RuntimeError('C++ batch process failed; rerun to resume')
                    new_configs+=job_count
                    print(f'Completed: {dataset.name}; {seen:,} metric rows saved',flush=True)
                except KeyboardInterrupt:
                    p.terminate()
                    con.commit()
                    raise
                finally:
                    if p.poll() is None:
                        p.terminate()
                        try: p.wait(timeout=5)
                        except subprocess.TimeoutExpired: p.kill()
                    jobfile.unlink(missing_ok=True)
                if args.max_runs and new_configs>=args.max_runs:
                    stopped=True
                    break
            if stopped:
                break
    except KeyboardInterrupt:
        print(f'Interrupted; {new_rows:,} new metric rows saved (resume supported).',flush=True)
    return new_rows


def main():
    parser=argparse.ArgumentParser(description='Batch StableSketch exhaustive grid; reuse existing SQLite')
    parser.add_argument('--dataset-list',type=Path,required=True)
    parser.add_argument('--dataset-root',type=Path,default=DATASET_ROOT)
    parser.add_argument('--expected-count',type=int,default=19)
    parser.add_argument('--budgets',type=comma_ints,default=[16,32,64])
    parser.add_argument('--phis',type=comma_phis,default=[0.001,0.003,0.005])
    parser.add_argument('--seeds',type=comma_ints,default=[13])
    parser.add_argument('--runner',type=Path,default=RUNNER)
    parser.add_argument('--output-dir',type=Path,default=OUT)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--plan',action='store_true')
    group.add_argument('--run',action='store_true')
    group.add_argument('--export',action='store_true')
    parser.add_argument('--max-runs',type=int,default=0,help='limit NEW (depth,width) configurations for a smoke test')
    parser.add_argument('--retry-errors',action='store_true')
    args=parser.parse_args()
    if args.max_runs<0: parser.error('--max-runs must be >=0')
    datasets=datasets_from_manifest(args.dataset_list.resolve(),args.dataset_root.resolve(),args.expected_count,parser)
    paircounts={b:sum(max_width(b*1024,d) for d in range(1,max_depth(b*1024)+1)) for b in args.budgets}
    nwork=len(datasets)*len(args.phis)*len(args.seeds)
    print(f'Datasets: {len(datasets)}; phis: {args.phis}; budgets: {args.budgets} KiB; seeds: {args.seeds}')
    for b,c in paircounts.items():print(f'  {b} KiB: {c:,} legal (d,w) pairs')
    print(f'Raw budget rows: {sum(paircounts.values())*nwork:,}; unique insertions with 3-phi reuse: {max(paircounts.values())*len(datasets)*len(args.seeds):,}',flush=True)
    if args.plan: return
    args.output_dir.mkdir(parents=True,exist_ok=True)
    db=args.output_dir/'stable_full_grid.sqlite3'
    csvpath=args.output_dir/'stable_grid_all_16_32_64.csv'
    con=sqlite3.connect(str(db),timeout=30)
    init_db(con)
    try:
        if args.run:
            if not args.runner.is_file():parser.error(f'batch executable missing: {args.runner}')
            run_main(args,datasets,con)
        print('Exporting all saved measurements without filtering...',flush=True)
        rows=export_csv(con,datasets,args.phis,args.budgets,args.seeds,csvpath)
        print(f'Exported {rows:,} rows: {csvpath}',flush=True)
    finally:
        con.close()

if __name__=='__main__':
    main()
