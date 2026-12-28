"""Single-stream HH evaluation. Budgets are for logical state, in bytes."""
import argparse
import csv
import hashlib
import json
import platform
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from build import build, digest, source_hashes, ROOT, FLAGS

ENGINES = dict(HeavyLocker='LOCK_STABLE', StableSketch='LOCK_STABLE',
               ElasticSketch='ELASTIC', WavingSketch='WAVE', SpaceSaving='SPACE',
               CMHeap='HEAPS', CountHeap='HEAPS')
PHI = (1, 2, 5, 10)  # units of one ten-thousandth
LEVELS = (50, 70, 95)
ALPHAS = ('0.3','0.5','0.6','0.9','1.5','2.1','2.5','3.0')


def memory(name, a, b=0, c=0):
    # Logical fields: data, auxiliary arrays/index, live global/hash state.
    if name == 'HeavyLocker':
        return 48*a, (a+7)//8, 4+4+8  # 6 pairs, lock bits, seen/hash/RNG
    if name == 'StableSketch':
        return 12*a*b, 0, 8*a+8
    if name == 'ElasticSketch':
        return 56*a, 4*a+b, 4  # seven pairs, guard and light array
    if name == 'WavingSketch':
        return 64*a, 4*a, 12
    if name == 'SpaceSaving':
        return 8*a, 8*a+16*a+9*(10+4*a//3), 8
    if name in ('CMHeap','CountHeap'):
        return 8*a+4*b*c, 18*a, 4+(4*b+8 if name=='CMHeap' else 8*b)
    raise ValueError(name)


def grid(cap, pilot=False):
    # Fixed grid independent of the labels and all experimental outcomes.
    depths = (3,) if pilot else (1,2,3,4,5,6,7,8)
    shares = (50,) if pilot else (10,25,50,75,90)
    for name, b, upper in [('HeavyLocker',7,cap//48), ('WavingSketch',0,cap//68),
                           ('SpaceSaving',0,cap//32)]:
        lo, hi = 0, upper+1
        while hi-lo > 1:
            mid = (lo+hi)//2
            if sum(memory(name,mid,b)) <= cap:
                lo = mid
            else:
                hi = mid
        if lo:
            yield name, lo, b, 0
    for d in depths:
        w = (cap-8*d-8)//(12*d)
        if w>0:
            yield 'StableSketch', d, w, 0
    for share in shares:
        buckets = max(1,(cap-4)*share//6000)
        light = cap-4-60*buckets
        if light>0:
            yield 'ElasticSketch', buckets, light, 0
        for name in ('CMHeap','CountHeap'):
            for d in depths:
                left = cap-memory(name,0,d,0)[2]
                k = max(2, 2*(left*share//5200))
                w = (left-26*k)//(4*d)
                if w>0:
                    yield name, k, d, w


def prepare(data, target):
    if not data or len(data)%13 or len(data)//13>100_000_000:
        raise ValueError('Expected 1..100000000 complete 13-byte records')
    packed = bytearray(len(data)//13*4)
    for i in range(4):
        packed[i::4] = data[i::13]
    target.write_bytes(packed)
    return Counter(k for k, in struct.iter_unpack('<I',packed))


def metrics(truth, estimated, threshold):
    pred = {k for k,v in estimated.items() if v>=threshold}
    hits = truth & pred
    tp, p, h = len(hits), len(pred), len(truth)
    return dict(true_hh=h, predicted=p, tp=tp, fp=p-tp, fn=h-tp,
                precision=(tp/p if p else 0) if h else None,
                recall=tp/h if h else None, f1=2*tp/(p+h) if h else None)


def passed(row, level):
    return row['true_hh']>0 and row['tp']*100>=level*max(row['true_hh'],row['predicted'])


def query(workers, stream, cfg, seed, phi):
    name,a,b,c=cfg
    cmd = [workers[ENGINES[name]], name, stream, str(a),str(b),str(c),str(seed),str(phi)]
    raw = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    result = {}
    for line in raw.splitlines():
        k,v=map(int,line.split())
        if not 0<=k<=0xffffffff or v<=0:
            raise ValueError('Invalid candidate')
        result[k]=max(v,result.get(k,0))
    canonical = b''.join(struct.pack('<II',k,v) for k,v in sorted(result.items()))
    return result, hashlib.sha256(canonical).hexdigest()


def table(path, rows):
    with path.open('x', newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def evaluate(path, stream, workers, configs, seeds, out):
    data=path.read_bytes()
    n=len(data)//13
    counts=prepare(data,stream)
    thresholds={p:(p*n+9999)//10000 for p in PHI}
    truth={p:{k for k,v in counts.items() if v>=t} for p,t in thresholds.items()}
    winners={}
    raw=[]
    for cfg in configs:
        name,a,b,c=cfg
        sizes=memory(*cfg)
        base=dict(dataset=path.name,algorithm=name,a=a,b=b,c=c,main_B=sizes[0],
                  aux_B=sizes[1],state_B=sizes[2],logical_B=sum(sizes))
        groups={p:[] for p in PHI}
        for seed in seeds:
            for p in PHI:
                if p==PHI[0] or name=='HeavyLocker':
                    est,sha=query(workers,stream,cfg,seed,p)
                row=dict(base,seed=seed,n=n,phi=p/10000,threshold=thresholds[p],
                         candidates_sha256=sha,**metrics(truth[p],est,thresholds[p]))
                for level in LEVELS:
                    row['pass'+str(level)]=int(passed(row,level)) if truth[p] else None
                raw.append(row)
                groups[p].append(row)
        for p in PHI:
            for level in LEVELS:
                key=(p,level,name)
                if all(passed(r,level) for r in groups[p]):
                    if key not in winners or sum(sizes)<winners[key]['logical_B']:
                        winners[key]=base
    table(out/(path.stem+'_trials.csv'),raw)
    summary=[]
    for p in PHI:
        for level in LEVELS:
            best=min((v['logical_B'] for (q,r,_),v in winners.items() if (p,level)==(q,r)),default=None)
            for name in ENGINES:
                win=winners.get((p,level,name))
                status='NO_TRUE_HH' if not truth[p] else 'PASS' if win else 'NO_PASS_IN_GRID'
                summary.append(dict(dataset=path.name,phi=p/10000,threshold=thresholds[p],
                       true_hh=len(truth[p]),level=level,algorithm=name,status=status,
                       best_in_grid=int(bool(win and win['logical_B']==best)),
                       **{k:win[k] if win else None for k in ('a','b','c','main_B','aux_B','state_B','logical_B')}))
    table(out/(path.stem+'_summary.csv'),summary)
    print(path.name,len(raw),'observations',flush=True)
    return dict(name=path.name,sha256=hashlib.sha256(data).hexdigest(),n=n,
                keys_sha256=digest(stream),observations=len(raw))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True,help='new directory only')
    parser.add_argument('--mode',choices=('pilot','grid'),default='pilot')
    parser.add_argument('--data',type=Path,nargs='+')
    parser.add_argument('--seeds',type=int,nargs='+',default=[13,37,101])
    parser.add_argument('--step',type=int,default=1024)
    parser.add_argument('--budget',type=int,default=65536)
    args=parser.parse_args()
    if not 1<=args.step<=args.budget<=65536 or args.budget<512:
        parser.error('require step >=1 and 512 <= budget <= 65536 bytes')
    if len(set(args.seeds))!=len(args.seeds) or not all(1<=s<=1228 for s in args.seeds):
        parser.error('use distinct seeds in [1,1228]')
    if args.mode=='grid' and len(args.seeds)<3:
        parser.error('grid requires at least three seeds')
    pilot=args.mode=='pilot'
    paths=args.data or [ROOT/'datasets/converted'/('zipf_'+a+'_2m.dat') for a in (ALPHAS[:1] if pilot else ALPHAS)]
    if len({p.stem for p in paths})!=len(paths) or not all(p.is_file() for p in paths):
        parser.error('missing dataset or duplicate stem')
    caps=[args.budget] if pilot else [*range(args.step,args.budget,args.step),args.budget]
    configs=sorted({cfg for cap in caps for cfg in grid(cap,pilot)})
    if {x[0] for x in configs}!=set(ENGINES) or any(sum(memory(*x))>args.budget for x in configs):
        raise ValueError('incomplete or over-budget grid')
    args.out.mkdir(parents=True,exist_ok=False)
    workers=build(args.out/'bin')
    manifest=dict(version='fair_v1',mode=args.mode,accounting='logical_v1',threshold='>=ceil(phi*N)',
         qualification='same configuration passes both metrics on all seeds',seeds=args.seeds,
         caps=caps,configs=configs,levels=LEVELS,phi=[p/10000 for p in PHI],
         platform=platform.platform(),python=sys.version,flags=FLAGS,
         compiler=subprocess.check_output(['g++','--version'],text=True).splitlines()[0],
         binaries={k:digest(v) for k,v in workers.items()},
         sources=source_hashes(),heap_header_sha256=digest(args.out/'bin/heap_kernels.h'),inputs=[])
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        for path in paths:
            manifest['inputs'].append(evaluate(path,Path(tmp)/'keys.bin',workers,configs,args.seeds,args.out))
    manifest['tables']={f.name:digest(f) for f in args.out.glob('*.csv')}
    (args.out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')


if __name__=='__main__':
    main()
