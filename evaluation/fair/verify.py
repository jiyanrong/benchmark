"""Check a completed fair_v1 run against DAT files and raw trial counts."""
import csv
import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from build import ROOT, digest, source_hashes
from benchmark import ENGINES, PHI, LEVELS, memory, grid


def verify(folder, data):
    meta=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    assert meta['version']=='fair_v1' and meta['accounting']=='logical_v1'
    assert source_hashes()==meta['sources'], 'source version changed'
    for k,v in meta['binaries'].items():
        assert digest(folder/'bin'/(k+'.exe'))==v
    for k,v in meta['tables'].items():
        assert digest(folder/k)==v
    configs={tuple(c) for c in meta['configs']}
    assert configs=={cfg for cap in meta['caps'] for cfg in grid(cap,meta['mode']=='pilot')}
    seeds=set(meta['seeds'])
    total=0
    for info in meta['inputs']:
        path=data/info['name']
        assert digest(path)==info['sha256']
        exact=Counter(x for x, in struct.iter_unpack('<I9x',path.read_bytes()))
        n=sum(exact.values())
        assert n==info['n']
        true={p:sum(v*10000>=p*n for v in exact.values()) for p in PHI}
        seen=set()
        passes=defaultdict(set)
        with (folder/(path.stem+'_trials.csv')).open() as f:
            for r in csv.DictReader(f):
                cfg=(r['algorithm'],int(r['a']),int(r['b']),int(r['c']))
                p=round(float(r['phi'])*10000)
                seed=int(r['seed'])
                assert r['dataset']==path.name and cfg in configs and seed in seeds and p in PHI
                assert (cfg,seed,p) not in seen
                seen.add((cfg,seed,p))
                assert int(r['threshold'])==(n*p+9999)//10000 and int(r['n'])==n
                sizes=tuple(int(r[k]) for k in ('main_B','aux_B','state_B'))
                assert sizes==memory(*cfg) and sum(sizes)==int(r['logical_B'])<=max(meta['caps'])
                h,m,x=map(int,(r['true_hh'],r['predicted'],r['tp']))
                assert h==true[p] and 0<=x<=min(m,h)
                assert (int(r['fp']),int(r['fn']))==(m-x,h-x)
                if h:
                    assert float(r['precision'])==(x/m if m else 0)
                    assert float(r['recall'])==x/h and float(r['f1'])==2*x/(m+h)
                else:
                    assert all(not r[k] for k in ('precision','recall','f1'))
                for lev in LEVELS:
                    ok=h>0 and x*100>=lev*h and x*100>=lev*m
                    assert r['pass'+str(lev)]==(str(int(ok)) if h else '')
                    if ok:
                        passes[cfg,p,lev].add(seed)
        assert len(seen)==len(configs)*len(PHI)*len(seeds)==info['observations']
        total+=len(seen)
        best={}
        for (cfg,p,lev),matches in passes.items():
            if matches==seeds:
                key=(p,lev,cfg[0])
                best[key]=min(best.get(key,10**12),sum(memory(*cfg)))
        checked=set()
        with (folder/(path.stem+'_summary.csv')).open() as f:
            for r in csv.DictReader(f):
                p=round(float(r['phi'])*10000)
                lev=int(r['level'])
                name=r['algorithm']
                key=p,lev,name
                assert key not in checked and int(r['true_hh'])==true[p]
                checked.add(key)
                assert r['status']==('NO_TRUE_HH' if not true[p] else 'PASS' if key in best else 'NO_PASS_IN_GRID')
                won=key in best and best[key]==min(best.get((p,lev,k),10**12) for k in ENGINES)
                assert int(r['best_in_grid'])==won
                if key in best:
                    cfg=(name,int(r['a']),int(r['b']),int(r['c']))
                    assert passes[cfg,p,lev]==seeds and sum(memory(*cfg))==best[key]==int(r['logical_B'])
                else:
                    assert not r['logical_B']
        assert checked=={(p,l,k) for p in PHI for l in LEVELS for k in ENGINES}
        print(path.name,true)
    print('Verified',total,'trials')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Do not use -O')
    verify(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/'datasets/converted')
