"""Generate V8 manifest, excluding every configuration in the historical CSVs.
Baseline V5+V7 bundle is bundled for reproducibility; also scan V6/V8 local outputs.
Only memory-promising triples are proposed. Not exhaustive; no accuracy used to filter
already tested results away, only to guide the location of NEW experiments.
"""
import csv, gzip, math, pathlib, random, sys

HERE = pathlib.Path(__file__).resolve().parent
BASE = HERE.parent
BASELINE = HERE / 'baseline_v5_v7.csv.gz'
DATASETS = [('07','0.7'),('1.5','1.5'),('3.0','3.0'),('5.0','5.0')]
PHIS=(0.001,0.003,0.005)
BUDGET=65536
N_TARGET=85000


def iter_csv(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    try:
        with opener(path,'rt',newline='',encoding='utf-8-sig') as stream:
            yield from csv.DictReader(stream)
    except (OSError,UnicodeError,csv.Error) as e:
        print('WARNING cannot read',path,e,flush=True)


def cm_mem(k,d,w):
    return 32*k+(64 if k%2==0 else 40)+8+20*d+4*d*w


def approx_count_mem(k,d,w):
    # Conservative planning model; C++ runner independently checks actual memory.
    return 100*k+104+32*d+4*d*w


def estimate_mem(kind,k,d,w):
    return cm_mem(k,d,w) if kind=='cm' else approx_count_mem(k,d,w)


def generate(kind,tag,alpha,history,base_history):
    dataset=f'zipf_{alpha}_2m'
    key=(('CMHeap' if kind=='cm' else 'CountHeap'),dataset)
    records=history.get(key,[])
    done=set(base_history.get(key,set()))
    # Re-read saved V6 progress, if present. Also include any partial V8 output.
    older=[BASE/f'full_v6_{kind}_zipf{tag}.csv',BASE/f'full_v6_{kind}_zipf{alpha}.csv',
           BASE/'v8_six_hours_results'/f'{kind}_zipf{tag}_v8.csv']
    for path in older:
        if path.exists():
            for r in iter_csv(path):
                try:done.add((int(r['heap_capacity']),int(r['depth']),int(r['width'])))
                except (ValueError,KeyError,TypeError):pass
    qualified={}
    candidates_per_phi={}
    for phi in PHIS:
        matches=[r for r in records if abs(float(r['phi'])-phi)<1e-8]
        good=[r for r in matches if r.get('status')=='ok' and float(r['precision'])>=.95 and float(r['recall'])>=.95]
        if not good: raise RuntimeError(f'No qualified base for {key} phi={phi}; cannot generate targeted V8')
        qualified[phi]=sorted(good,key=lambda r:int(float(r['memory_bytes'])))
        candidates_per_phi[phi] = (int(float(good[0]['true_hh'])) if good else 0)
    threshold={p:int(qualified[p][0]['memory_bytes']) for p in PHIS}
    min_k={p: math.ceil(.95*int(qualified[p][0]['true_hh'])) for p in PHIS}
    rng=random.Random(20261214 + (0 if kind=='cm' else 30001) + DATASETS.index((tag,alpha))*911)
    chosen=[];seen=set(done)
    def add(k,d,w):
        if k<2 or d<1 or w<1 or d>12: return False
        x=(k,d,w)
        if x in seen:return False
        mem=estimate_mem(kind,k,d,w)
        if mem>BUDGET or not any(k>=min_k[p] and mem<threshold[p] for p in PHIS):return False
        seen.add(x);chosen.append(x);return True
    # (A) Favor local neighborhoods around ALL top feasible baselines for every phi.
    for phi in (0.001,0.003,0.005):
        for r in qualified[phi][:120]:
            k0,d0,w0=map(lambda v:int(float(v)),[r['heap_capacity'],r['depth'],r['width']])
            for dk in (-12,-8,-5,-3,-2,-1,0,1,2,3,5,8,12):
                for dd in (-2,-1,0,1,2):
                    for dw in (-64,-32,-16,-8,-4,-2,-1,0,1,2,4,8,16,32,64):
                        add(k0+dk,d0+dd,w0+dw)
                        if len(chosen)>=N_TARGET:break
                    if len(chosen)>=N_TARGET:break
                if len(chosen)>=N_TARGET:break
            if len(chosen)>=N_TARGET:break
        if len(chosen)>=N_TARGET:break
    local_count=len(chosen)
    # (B) Broad integer search with stratified memory target and variable depth.
    attempts=0
    while len(chosen)<N_TARGET and attempts<N_TARGET*75:
        attempts+=1
        phi=rng.choices(PHIS,weights=(60,25,15))[0]
        req=min_k[phi]
        best=qualified[phi][rng.randrange(min(45,len(qualified[phi])))]
        best_k=int(float(best['heap_capacity']))
        how=rng.randrange(100)
        if how<35:k=req+rng.randrange(0, min(70,max(2,2*req)))
        elif how<72:k=max(req,best_k+rng.randrange(-40,41))
        else:k=rng.randrange(req,min(2046,max(req+2,3*best_k+60)))
        if k<req:continue
        d=rng.choices(range(1,13),weights=(4,9,17,17,14,11,8,6,4,3,2,1))[0]
        if rng.random()<.2:d=max(1,min(12,int(float(best['depth']))+rng.randrange(-2,3)))
        low=estimate_mem(kind,k,d,1)
        hi=min(threshold[phi]-1,BUDGET)
        if low>=hi:continue
        frac=rng.random()
        if rng.random()<.3:frac=.70+.30*frac
        elif rng.random()<.3:frac=frac**2
        mem_target=low+(hi-low)*frac
        rough_w=max(1,int((mem_target-estimate_mem(kind,k,d,0))/(4*d)))
        w=max(1,rough_w+rng.randrange(-15,16))
        add(k,d,w)
    output=HERE/'candidates'/f'{kind}_zipf{tag}.txt'
    output.parent.mkdir(parents=True,exist_ok=True)
    # Priority: varied memory regions and parameter families, not only smallest memory.
    # Interleave roughly ascending memory bins to avoid testing only one narrow region.
    buckets=[[] for _ in range(16)]
    for t in chosen:
        m=estimate_mem(kind,*t)
        idx=min(15,int(16*m/BUDGET))
        buckets[idx].append(t)
    order=[]
    while any(buckets):
        for b in buckets:
            if b:order.append(b.pop(0))
    with output.open('w',encoding='ascii') as out:
        for k,d,w in order:out.write(f'{k} {d} {w}\n')
    print(f'{output.name}: {len(order):,} unique NEW candidates; excluded {len(done):,} historical; local={local_count:,}; attempts={attempts:,}',flush=True)


def main():
    history={};sets={}
    for r in iter_csv(BASELINE):
        try:
            algo=r['algorithm'];ds=r['dataset'];k=int(r['heap_capacity']);d=int(r['depth']);w=int(r['width'])
            key=(algo,ds)
            history.setdefault(key,[]).append(r)
            sets.setdefault(key,set()).add((k,d,w))
        except (KeyError,TypeError,ValueError):continue
    for kind in ('cm','count'):
        for tag,alpha in DATASETS:
            manifest=HERE/'candidates'/f'{kind}_zipf{tag}.txt'
            if manifest.exists():
                print(f'KEEP existing manifest {manifest.name} (resume safety)',flush=True)
            else:generate(kind,tag,alpha,history,sets)
    print('ALL manifests ready',flush=True)

if __name__=='__main__':main()
