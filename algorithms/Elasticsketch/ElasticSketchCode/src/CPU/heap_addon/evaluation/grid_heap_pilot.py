#!/usr/bin/env python3
"""Small, resumable CMHeap/CountHeap parameter sweep.  No original-baseline files changed.
Run from Windows PowerShell: py evaluation/grid_heap_pilot.py --dataset ...
"""
import argparse
import csv
import itertools
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SRC = HERE / 'demo' / 'hh_heap_runner.cpp'
HASH = HERE / 'common' / 'BOBHash32.cpp'
OUTDIR = HERE / 'grid_pilot_results'
EXEDIR = HERE / 'grid_pilot_build'
FIELDS = ['algorithm','dataset','phi','memory_budget_kb','seed','heap_capacity','depth','width','cm_requested_bytes','memory_bytes','total_records','threshold','true_hh','predicted_hh','correct_hh','precision','recall','f1','aae','are','insert_mpps','hh_query_ms','status','error']

def parse_args():
    p=argparse.ArgumentParser(description='Resumable CMHeap & CountHeap 16KB pilot; writes all attempted configs to CSV')
    p.add_argument('--dataset',required=True,help='Absolute path to 13-byte DAT file')
    p.add_argument('--phi',type=float,default=0.001)
    p.add_argument('--budget-kb',type=int,default=16)
    p.add_argument('--k',default='64,80,96,128,160',help='Comma-separated heap capacities')
    p.add_argument('--depth',default='2,3',help='Comma-separated d values')
    p.add_argument('--cm-bytes',default='1024,2048,4096,8192',help='Comma-separated CM byte targets')
    p.add_argument('--methods',default='CMHeap,CountHeap')
    p.add_argument('--compiler',default='g++')
    p.add_argument('--force',action='store_true',help='Ignore previous CSV rows')
    return p.parse_args()

def ints(s):
    r=sorted(set(int(x.strip()) for x in s.split(',') if x.strip()))
    if not r or any(x<=0 for x in r):raise ValueError('positive integer choices required')
    return r

def exec_result(cmd, timeout=180):
    return subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,errors='replace',timeout=timeout)

def main():
    a=parse_args()
    dataset=Path(a.dataset).resolve()
    if not dataset.is_file():raise SystemExit('Data file not found: '+str(dataset))
    if dataset.stat().st_size%13:raise SystemExit('DAT file size must be multiple of 13')
    if not 0<a.phi<1 or a.budget_kb<=0:raise SystemExit('Bad phi or budget')
    if not SRC.exists() or not HASH.exists():raise SystemExit('Run this script under the heap_addon directory')
    ks=ints(a.k); ds=ints(a.depth); cm=ints(a.cm_bytes)
    methods=[x.strip() for x in a.methods.split(',')]
    if any(x not in ('CMHeap','CountHeap') for x in methods):raise SystemExit('Unknown method')
    jobs=list(itertools.product(methods,ks,ds,cm))
    OUTDIR.mkdir(exist_ok=True); EXEDIR.mkdir(exist_ok=True)
    filetag=f'{dataset.stem}_phi{a.phi:g}_{a.budget_kb}KB'
    csv_path=OUTDIR/('heap_pilot_'+filetag+'.csv')
    old=[]
    if csv_path.exists() and not a.force:
        with csv_path.open('r',encoding='utf-8-sig',newline='') as f:old=list(csv.DictReader(f))
    seen={ (x['algorithm'],int(x['heap_capacity']),int(x['depth']),int(x['cm_requested_bytes'])) for x in old if x.get('heap_capacity') and x.get('depth') and x.get('cm_requested_bytes') }
    if a.force:old=[];seen=set()
    remaining=[j for j in jobs if j not in seen]
    print(f'Jobs={len(jobs)} already_done={len(seen)} remaining={len(remaining)}',flush=True)
    print('Output:',csv_path,flush=True)
    if not csv_path.exists() or a.force:
        with csv_path.open('w',encoding='utf-8-sig',newline='') as f:csv.DictWriter(f,fieldnames=FIELDS).writeheader()
    durations=[]
    for ix,(method,k,d,cm_bytes) in enumerate(remaining,1):
        start=time.monotonic()
        row={field:'' for field in FIELDS}
        row.update(algorithm=method,dataset=dataset.stem,phi=a.phi,memory_budget_kb=a.budget_kb,seed=13,heap_capacity=k,depth=d,cm_requested_bytes=cm_bytes,status='error')
        try:
            kind=1 if method=='CMHeap' else 2
            exe=EXEDIR / f'{method}_k{k}_d{d}.exe'
            if not exe.exists():
                cmd=[a.compiler,'-std=c++17','-O2',f'-DHEAP_KIND={kind}',f'-DHEAP_CAPACITY={k}',f'-DHASH_ROWS={d}',str(SRC),str(HASH),'-o',str(exe)]
                c=exec_result(cmd,timeout=180)
                if c.returncode:raise RuntimeError('compile: '+(c.stderr or c.stdout)[-800:])
            r=exec_result([str(exe),str(dataset),format(a.phi,'.12g'),str(cm_bytes),str(a.budget_kb*1024)],timeout=600)
            if r.returncode:
                problem=(r.stderr or r.stdout).strip()
                if 'exceeds total budget' in problem:row['status']='over_budget'
                else:row['status']='run_error'
                row['error']=problem[-500:]
            else:
                values={}
                for line in r.stdout.splitlines():
                    if '=' in line:
                        key,val=line.split('=',1);values[key.strip()]=val.strip()
                required=['memory_bytes','total_records','threshold','true_hh','predicted_hh','correct_hh','precision','recall','f1','aae','are','insert_mpps','hh_query_ms','width']
                missing=[key for key in required if key not in values]
                if missing:raise RuntimeError('Missing keys in program output: '+','.join(missing))
                for key in required:row[key]=values[key]
                if int(row['total_records'])!=dataset.stat().st_size//13:raise RuntimeError('total_records mismatch')
                if int(row['memory_bytes'])>a.budget_kb*1024:raise RuntimeError('reported over budget')
                row['status']='ok'
                if float(row['precision'])>=0.95 and float(row['recall'])>=0.95:row['status']='qualified'
        except (Exception) as e:
            row['error']=str(e)[-500:]
        with csv_path.open('a',encoding='utf-8-sig',newline='') as f:
            csv.DictWriter(f,fieldnames=FIELDS).writerow(row)
        elapsed=time.monotonic()-start;durations.append(elapsed)
        eta=sum(durations)/len(durations)*(len(remaining)-ix)
        print(f'[{ix}/{len(remaining)}] {method:9} k={k:<4} d={d} cm={cm_bytes:<6} status={row["status"]:12} mem={row["memory_bytes"] or "-":>7} P={row["precision"] or "-":>7} R={row["recall"] or "-":>7} ETA~{eta/60:.1f}min',flush=True)
    with csv_path.open('r',encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    print('\nPilot qualified minimum memory by method:')
    for method in methods:
        eligible=[r for r in rows if r.get('algorithm')==method and r.get('status')=='qualified']
        best=min(eligible,key=lambda r:int(r['memory_bytes'])) if eligible else None
        print(f'{method}: '+(f'{best["memory_bytes"]} bytes, k={best["heap_capacity"]}, d={best["depth"]}, cm={best["cm_requested_bytes"]}' if best else 'none in pilot search'))
    print('CSV:',csv_path)
    print('NOTICE: pilot only. AAE/ARE and query-timing methodology still require cross-baseline alignment.')

if __name__=='__main__':
    main()
