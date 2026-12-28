#!/usr/bin/env python3
"""StableSketch sequential, resumable, increasing-actual-memory HH experiments.
Requires the existing grid_stable.py and C++ main_hitter_batch executable.
No monitor script or JSON progress files are created.
"""
import argparse
import csv
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from grid_stable import mem_bytes, max_depth, max_width, METRICS, RUNNER, ROOT

ALPHAS = ('0.3', '0.5', '0.6', '0.9', '1.5', '2.1', '2.5', '3.0')
PHIS = ('0.000100', '0.000200', '0.000500', '0.001000')
LEVELS = (0.50, 0.70, 0.95)
MAX_BYTES = 64 * 1024
SEED = 13
OUT = ROOT / 'results' / 'NEW_ZIPF_3LEVEL' / 'StableSketch'
LEGACY_DB = ROOT / 'results' / 'StableSketch' / 'stable_full_grid.sqlite3'
DATA_DIR = ROOT / 'datasets' / 'converted'
FIELDS = ['dataset', 'phi', 'seed', 'depth', 'width', 'memory_bytes', 'total_records',
          'true_hh', 'predicted_hh', 'correct_hh', 'precision', 'recall', 'f1', 'aae', 'are',
          'insert_mpps', 'hh_query_ms', 'status', 'error']
SUMMARY_FIELDS = ['dataset','phi','level','status','memory_bytes','memory_kb',
                  'depth','width','precision','recall','tested_configs','max_memory_bytes','source']


def workload_file(alpha):
    return DATA_DIR / f'zipf_{alpha}_2m.dat'


def data_csv(alpha):
    return OUT / f'StableSketch_Zipf_{alpha}_seed13.csv'


def legacy_best(alpha):
    if alpha not in ('1.5', '3.0'):
        return None
    if not LEGACY_DB.is_file():
        raise RuntimeError(f'Missing legacy SQLite DB for Zipf {alpha}: {LEGACY_DB}')
    db = sqlite3.connect(f'file:{LEGACY_DB.as_posix()}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    path = str(workload_file(alpha))
    # Historical dataset column uses WSL path; basename match intentionally scoped.
    rows = db.execute('''SELECT * FROM runs WHERE dataset LIKE ? AND phi=? AND seed=? AND status='ok' ''',
                      (f'%/zipf_{alpha}_2m.dat', '0.001000', SEED)).fetchall()
    db.close()
    if not rows:
        raise RuntimeError(f'No successful historical StableSketch rows for {alpha} phi=0.001')
    winners = {}
    for level in LEVELS:
        valid = [r for r in rows if float(r['precision']) >= level and float(r['recall']) >= level
                 and int(r['memory_bytes']) <= MAX_BYTES]
        if valid:
            r = min(valid, key=lambda x: (int(x['memory_bytes']), int(x['depth']), int(x['width'])))
            winners[level] = dict(r)
        else:
            winners[level] = None
    return winners, len(set((int(r['depth']), int(r['width'])) for r in rows))


def read_rows(path):
    if not path.exists():
        return []
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def solve(alpha, args):
    path = workload_file(alpha)
    if not path.is_file() or path.stat().st_size != 26_000_000:
        raise RuntimeError(f'Dataset missing or not 2M x 13 bytes: {path}')
    csv_path = data_csv(alpha)
    old = read_rows(csv_path)
    saved = {}
    best = {}
    no_hh = set(['0.001000']) if alpha == '0.3' else set()
    for r in old:
        key = (int(r['depth']), int(r['width']), f"{float(r['phi']):.6f}")
        if r['status'] in ('ok', 'no_true_hh'):
            saved[key] = r
        if r['status'] == 'no_true_hh':
            no_hh.add(key[2])
        if r['status'] != 'ok':
            continue
        phi = key[2]
        if float(r['precision']) >= .95 and float(r['recall']) >= .95:
            if phi not in best or int(r['memory_bytes']) < int(best[phi]['memory_bytes']):
                best[phi] = r
    phis = [p for p in PHIS if not (alpha in ('1.5','3.0') and p == '0.001000') and p not in no_hh]
    jobs = []
    for d in range(1, max_depth(MAX_BYTES) + 1):
        for w in range(1, max_width(MAX_BYTES, d) + 1):
            m = mem_bytes(d,w)
            mask = 0
            for i,p in enumerate(phis):
                if (d,w,p) not in saved and (p not in best or m < int(best[p]['memory_bytes'])):
                    mask |= 1 << i
            if mask:
                jobs.append((m,d,w,mask))
    jobs.sort()
    print(f'[DATASET] Zipf_{alpha}: existing rows={len(old)}, new pairs={len(jobs)}, active phis={phis}', flush=True)
    if not jobs:
        return False
    if not args.runner.is_file():
        raise RuntimeError(f'Missing C++ runner: {args.runner}. Build it before starting experiments.')
    if not csv_path.exists():
        with csv_path.open('w',newline='',encoding='utf-8') as f:
            csv.DictWriter(f,fieldnames=FIELDS).writeheader()
    batch = jobs[:args.max_new] if args.max_new else jobs
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.tsv', prefix='stable_jobs_',delete=False) as f:
        jobfile = Path(f.name)
        for _,d,w,mask in batch:
            f.write(f'{d}\t{w}\t{mask}\n')
    command = [str(args.runner.resolve()),str(path.resolve()),str(jobfile),','.join(phis),str(SEED)]
    started=time.monotonic()
    new_rows=0
    new_pairs=0
    last_pair=None
    early_stopped=False
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1, encoding='utf-8', errors='replace')
        try:
            with csv_path.open('a',newline='',encoding='utf-8') as output:
                writer=csv.DictWriter(output,fieldnames=FIELDS)
                for line in proc.stdout:
                    if not line.startswith('RESULT\t'):
                        continue
                    cols=line.rstrip('\r\n').split('\t')
                    if len(cols)!=17:
                        raise RuntimeError(f'Unexpected C++ batch row: {line[:200]}')
                    _,ds,ws,phisrc,*tail=cols
                    d,w=int(ds),int(ws)
                    phi=f'{float(phisrc):.6f}'
                    measurements=tail[:len(METRICS)]
                    status=tail[len(METRICS)]
                    if len(measurements)!=len(METRICS) or phi not in phis:
                        raise RuntimeError('Invalid metric row or phi from runner')
                    if int(measurements[0])!=mem_bytes(d,w):
                        raise RuntimeError(f'Memory mismatch for d={d}, w={w}')
                    r=dict(zip(METRICS,measurements))
                    r.update(dataset=f'Zipf_{alpha}',phi=phi,seed=SEED,depth=d,width=w,status=status,error='')
                    writer.writerow({k:r.get(k,'') for k in FIELDS})
                    output.flush()
                    saved[(d,w,phi)] = r
                    new_rows+=1
                    if status=='no_true_hh':
                        no_hh.add(phi)
                    if status=='ok' and float(r['precision'])>=.95 and float(r['recall'])>=.95:
                        if phi not in best or int(r['memory_bytes'])<int(best[phi]['memory_bytes']):
                            best[phi] = r
                    if (d,w)!=last_pair:
                        new_pairs+=1
                        last_pair=(d,w)
                        if new_pairs%100==0 or new_pairs==1:
                            seconds=time.monotonic()-started
                            print(f'[PROGRESS] Zipf_{alpha} pair={new_pairs}/{len(batch)} d={d} w={w} '
                                  f'mem={mem_bytes(d,w)/1024:.3f}KB '
                                  f'found95={len(best)}/{len(phis)} '
                                  f'speed={new_pairs/max(seconds,1):.2f} pairs/s',flush=True)
                    if all(p in best or p in no_hh for p in phis):
                        # Kill batch once all phi have minimum-memory qualified candidates.
                        early_stopped=True
                        proc.terminate()
                        break
            if early_stopped:
                proc.wait(timeout=10)
            else:
                code=proc.wait()
                if code:
                    raise RuntimeError(f'C++ runner exited {code}: {proc.stderr.read()[-1000:]}')
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
        print(f'[SAVED] Zipf_{alpha}: {new_rows} rows; '
              f'{new_pairs} new depth-width pairs; early_stop={early_stopped}',flush=True)
        return bool(args.max_new and len(jobs)>len(batch))
    finally:
        jobfile.unlink(missing_ok=True)


def build_summary():
    summary=[]
    for alpha in ALPHAS:
        rows=read_rows(data_csv(alpha))
        legacy=None
        if alpha in ('1.5','3.0'):
            legacy=legacy_best(alpha)
        for phi in PHIS:
            relevant=[r for r in rows if f"{float(r['phi']):.6f}"==phi and r['status']=='ok']
            tested=len(set((r['depth'],r['width']) for r in rows if f"{float(r['phi']):.6f}"==phi))
            for level in LEVELS:
                if alpha=='0.3' and phi=='0.001000':
                    summary.append(dict(dataset=f'Zipf_{alpha}',phi=phi,level=level,status='NO_TRUE_HH',
                                        max_memory_bytes=MAX_BYTES,source='known_truth'))
                    continue
                if legacy is not None and phi=='0.001000':
                    cand=legacy[0][level]
                    tested=legacy[1]
                    source='historical_sqlite'
                else:
                    valid=[r for r in relevant if float(r['precision'])>=level and float(r['recall'])>=level]
                    cand=min(valid,key=lambda r:(int(r['memory_bytes']),int(r['depth']),int(r['width']))) if valid else None
                    source='new_batch_csv'
                if cand:
                    summary.append(dict(dataset=f'Zipf_{alpha}',phi=phi,level=level,status='FOUND',
                        memory_bytes=cand['memory_bytes'],memory_kb=round(int(cand['memory_bytes'])/1024,6),
                        depth=cand['depth'],width=cand['width'],precision=cand['precision'],recall=cand['recall'],
                        tested_configs=tested,max_memory_bytes=MAX_BYTES,source=source))
                else:
                    # If no winner is found we cannot claim exhaustive search unless all 64KB pairs are present.
                    full_count=sum(max_width(MAX_BYTES,d) for d in range(1,max_depth(MAX_BYTES)+1))
                    status='NOT_FOUND_WITHIN_64KB' if tested>=full_count else 'INCOMPLETE'
                    summary.append(dict(dataset=f'Zipf_{alpha}',phi=phi,level=level,status=status,
                                        tested_configs=tested,max_memory_bytes=MAX_BYTES,source=source))
    target=OUT/'StableSketch_three_levels_summary.csv'
    temp=target.with_suffix('.csv.tmp')
    with temp.open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(summary)
    os.replace(temp,target)
    states={}
    for r in summary:
        states[r['status']]=states.get(r['status'],0)+1
    print(f'[SUMMARY] {len(summary)} rows -> {target.name}; {states}',flush=True)


def main():
    ap=argparse.ArgumentParser(description='Sequential and resumable StableSketch triple-precision min memory')
    ap.add_argument('--max-new',type=int,default=0,help='Smoke test: max new (depth,width) pairs per dataset')
    ap.add_argument('--runner',type=Path,default=RUNNER)
    args=ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    for alpha in ALPHAS:
        interrupted=solve(alpha,args)
        build_summary()
        if interrupted:
            print('[SMOKE] Reached test limit; saved CSVs and summary; run without --max-new to continue.',flush=True)
            break
    print('[END] Existing and new results saved; check summary status for completeness.',flush=True)

if __name__=='__main__':
    main()
