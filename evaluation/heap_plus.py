"""WSL companion to the unchanged heap_search_2stage.py. Strict > only.
Reads legacy results, writes separate finite-neighborhood pilot summaries.
Use --run to resume, --watch for read-only monitoring. Default is plan only."""
import sys, csv, time, json, os, datetime, tempfile, hashlib, argparse, subprocess, shutil, fcntl
from pathlib import Path
import heap_search_2stage as g
OLD=g.OUT
FAST=OLD.parent/'HEAP_FAST_STRICT_V1'
OUT=OLD.parent/'HEAP_PLUS_STRICT_V1'
TZ=datetime.timezone(datetime.timedelta(hours=8))
def now():return datetime.datetime.now(TZ)
LIMIT=datetime.datetime(2026,12,21,14,30,tzinfo=TZ)
def watch():
    import re
    while True:
        try:
            plus=(OUT/'progress.json').exists()
            s=json.loads(((OUT if plus else FAST)/'progress.json').read_text())
            msg=s['text']
            print('\033[2J\033[H'+('EXTENDED' if plus else 'FAST (base)')+'\n'+msg)
            if not plus:
                cm,ch=map(int,re.search(r'LEFT +CMH (\d+) +CH (\d+)',msg).groups())
                u,v=map(float,re.search(r'RATE +CMH ([.0-9]+)/s +CH ([.0-9]+)/s',msg).groups())
                eta=(cm+44971)/max(.01,u)+(ch+40103)/max(.01,v)
                print(f'COMBINED approx {100*(79572-cm-ch)/164646:.2f}%  ETA {eta/3600:.2f} h  FINISH {datetime.datetime.fromtimestamp(s["stamp"]+eta,TZ):%m-%d %H:%M} Beijing')
                if s['complete']:print('Base complete. Waiting for extension status.')
            if time.time()-s['stamp']>90:print('Stale data. Check run terminal.')
            if plus and (s['complete'] or s.get('paused')):return
        except (FileNotFoundError,ValueError):print('Waiting for progress...')
        time.sleep(30)
def shortlist(g,m,h,n,centers):
    seen=set()
    for _,k0,_,w0 in centers:
        ds={0,1,2,3}|{(w0*t+50)//100 for t in (1,2,3,4,5)}
        widths={w0+s*v for s in (-1,1) for v in ds if v<=w0//10}
        for k in range(max(k0-5,2),min(2048,k0+5)+1):
            for d in range(1,9):
                b=g.base(m,k,d,n)
                for w in widths:
                    if w>0 and b+4*d*w<=65536:seen.add((b+4*d*w,k,d,w))
    return seen
def read_file(p,valid,best,h,m):
    with p.open(newline='') as f:
        for r in csv.DictReader(f):
            i=g.PHIS.index(float(r['phi']))
            if int(r['true_hh'])!=h[i] or r['algorithm']!=g.names[m]:raise ValueError(str(p))
            k,d,w=[int(r[t]) for t in ('heap_capacity','depth','width')]
            key=k,d,w
            if valid is not None and key not in valid:continue
            if valid is not None:valid[key]|=1<<i
            if r['status']!='ok':continue
            b=int(r['memory_bytes'])
            if not 0<b<=g.BUDGET:raise ValueError(str(p))
            for j,t in enumerate(g.TIERS):
                if min(float(r['precision']),float(r['recall']))>=t:best[i,j]=min(best[i,j],(b,k,d,w))
def write_summary(m,jobs):
    rows=['algorithm,dataset,phi,level,true_hh,best_memory_bytes,heap_capacity,depth,width,status,finished,rule']
    for j in jobs:
        if j['m']!=m:continue
        for (i,l),v in sorted(j['best'].items()):
            h=j['h'][i];ok=v[0]<g.INF
            status='NO_TRUE_HH' if not h else ('FOUND_IN_GRID' if ok else 'NO_VALID_HIT_IN_GRID') if not j['tasks'] else ('BEST_SO_FAR' if ok else 'INCOMPLETE')
            values=','.join(map(str,v)) if ok else ',,,'
            rows.append(f"{g.names[m]},Zipf_{j['a']},{g.PHIS[i]},{g.TIERS[l]},{h},{values},{status},{int(not j['tasks'])},strict_gt")
    g.atomic(OUT/(g.names[m]+'_summary.csv'),'\n'.join(rows)+'\n')
def main():
    ap=argparse.ArgumentParser()
    arg=ap.add_mutually_exclusive_group()
    arg.add_argument('--run',action='store_true');arg.add_argument('--watch',action='store_true')
    ap.add_argument('--continue-later',action='store_true',help='explicitly lift the optional extension cutoff')
    args=ap.parse_args()
    if args.watch:return watch()
    def expired():return not args.continue_later and now()>=LIMIT
    print('WAITING for heap_fast.py to finish. No concurrent benchmark.')
    while not json.loads((FAST/'progress.json').read_text())['complete']:
        if expired():sys.exit('Time window closed. Base run unaffected.')
        time.sleep(15)
    if expired():sys.exit('Time window closed. Use completed fast summaries.')
    lock=(OLD/'run.lock').open('r+')
    for retry in range(10):
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
        except BlockingIOError:time.sleep(1)
    else:sys.exit('Another run holds the lock.')
    if not json.loads((FAST/'progress.json').read_text())['complete']:sys.exit('Fast run still active')
    print('Base complete. Checking data and saved configurations...')
    if not all(json.loads((OLD/'progress.json').read_text())['jobs'][f'coarse_{m}_{a}']['finished'] for m,a in g.keys):sys.exit('Missing completed coarse runs')
    hdr=g.ROOT/'algorithms/Elasticsketch/ElasticSketchCode/src/CPU/heap_addon/common'
    if not (hdr/'BOBHash32.cpp').exists():
        choices=list((g.ROOT/'algorithms').glob('**/heap_addon/common/BOBHash32.cpp'))
        if len(choices)!=1:raise FileNotFoundError(hdr)
        hdr=choices[0].parent
    tmp=tempfile.TemporaryDirectory(dir='/tmp');folder=Path(tmp.name);exe=folder/'runner'
    (folder/'runner.cpp').write_text(g.CPP)
    subprocess.run(['g++','-O2','-std=c++17','-march=native','-I',str(hdr),str(folder/'runner.cpp'),str(hdr/'BOBHash32.cpp'),'-o',str(exe)],check=True)
    g.INDEX=list(map(int,subprocess.check_output([str(exe),'--index']).split()))
    sig=hashlib.sha256(Path(g.__file__).read_bytes()+repr(g.INDEX).encode()+(hdr/'BOBHash32.cpp').read_bytes()+(hdr/'BOBHash32.h').read_bytes())
    facts={}
    for a in g.ALPHAS:
        raw=g.dataset(a).read_bytes();sig.update(raw)
        freq=g.Counter(raw[i:i+4] for i in range(0,len(raw),13))
        facts[a]=(tuple(sum(c>p*2000000 for c in freq.values()) for p in g.PHIS),len(freq))
        del freq,raw
    if sig.hexdigest()!=(OLD/'input.sha256').read_text():sys.exit('Original script, data or compiler memory layout differs. No results changed.')
    sig.update(Path(__file__).read_bytes())
    stamp=OUT/'signature.txt'
    if stamp.exists() and stamp.read_text()!=sig.hexdigest():sys.exit('Fast version mismatch. Keep runs separate.')
    jobs=[]
    for a in g.ALPHAS:
        for m in g.KINDS:
            h,n=facts[a];source=OLD/g.names[m]/('Zipf_'+a)
            dest=OUT/g.names[m]/('Zipf_'+a)
            with (source/'summary-coarse.csv').open() as f:rows=list(csv.DictReader(f))
            best={}
            for r in rows:
                i=g.PHIS.index(float(r['phi']));l=g.TIERS.index(float(r['level']))
                assert int(r['true_hh'])==h[i] and r['status'] in ('FOUND_IN_GRID','NO_VALID_HIT_IN_GRID','NO_TRUE_HH')
                best[i,l]=(int(r['best_memory_bytes'] or g.INF),0,0,0)
            assert len(best)==12
            done=set();rawbest={key:(g.INF,0,0,0) for key in best}
            for p in sorted(source.glob('coarse_*.csv')):g.ingest(p,rawbest,done,h)
            if any(rawbest[key][0]!=v[0] for key,v in best.items()):raise ValueError('Missing / altered coarse CSV: '+str(source))
            best=rawbest;centers={v for v in best.values() if v[0]<g.INF}
            candidates=sorted(v for v in shortlist(g,m,h,n,centers) if v[1:] not in done and g.mask(v,h,best))
            valid={v[1:]:0 for v in candidates}
            for p in sorted(source.glob('fine_*.csv')):read_file(p,valid,best,h,m)
            fast_dir=FAST/g.names[m]/('Zipf_'+a)
            for p in sorted(fast_dir.glob('batch_*.csv')):read_file(p,valid,best,h,m)
            with (FAST/(g.names[m]+'_summary.csv')).open() as fp:
                previous=[row for row in csv.DictReader(fp) if row['dataset']=='Zipf_'+a]
            if len(previous)!=12 or any(r['finished']!='1' or r['rule']!='strict_gt' or best[g.PHIS.index(float(r['phi'])),g.TIERS.index(float(r['level']))][0]>int(r['best_memory_bytes'] or g.INF) for r in previous):raise ValueError('Incomplete or inconsistent fast results: '+str(fast_dir))
            for p in sorted(dest.glob('batch_*.csv')):read_file(p,valid,best,h,m)
            tasks=[v for v in candidates if g.mask(v,h,best)&~valid[v[1:]]]
            print(g.names[m],a,'initial',len(candidates),'pending',len(tasks))
            jobs.append(dict(a=a,m=m,h=h,dest=dest,best=best,valid=valid,tasks=tasks,total=len(candidates)))
    if not args.run:return
    OUT.mkdir(parents=True,exist_ok=True);g.atomic(stamp,sig.hexdigest())
    for m in g.KINDS:write_summary(m,jobs)
    total=sum(j['total'] for j in jobs)
    timing={m:[0,0.] for m in g.KINDS}
    def report(j=None,live=0,paused=False):
        rates={m:(timing[m][0]+120)/(timing[m][1]+40) for m in g.KINDS}
        left={m:sum(len(q['tasks']) for q in jobs if q['m']==m) for m in g.KINDS}
        if j:left[j['m']]-=live
        rem=sum(left.values());eta=sum(left[m]/rates[m] for m in g.KINDS)
        done=sum(not q['tasks'] for q in jobs)
        pct=100*(1-rem/max(total,1))
        label=f"{g.names[j['m']]} Zipf {j['a']} | batch processed {live}" if j else 'ALL COMPLETE'
        msg=(f"CURRENT   {label}\nCOARSE    16/16    EXPANDED FINE    {done}/16\n"
             f"TOTAL     {pct:.3f}% of all fine candidates covered/pruned ({total-rem}/{total})\n"
             f"LEFT      CMH {left['cm']}   CH {left['count']}\n"
             f"RATE      CMH {rates['cm']:.2f}/s   CH {rates['count']:.2f}/s (initial estimate 3/s)\n"
             f"ETA       {eta/3600:.2f} h   FINISH  {now()+datetime.timedelta(seconds=eta):%Y-%m-%d %H:%M:%S} Beijing\n"
             f"UPDATED   {now():%Y-%m-%d %H:%M:%S} Beijing")
        if paused:msg='PAUSED at batch boundary. Use FAST for full comparison.\n'+msg
        g.atomic(OUT/'progress.json',json.dumps(dict(text=msg,paused=paused,stamp=time.time(),complete=j is None)))
        print(msg,flush=True)
    for j in jobs:
        m=j['m'];dest=j['dest'];dest.mkdir(parents=True,exist_ok=True)
        h=j['h'];best=j['best'];valid=j['valid']
        while j['tasks']:
            if expired():report(j,paused=True);return
            report(j);tick=time.monotonic();batch=j['tasks'][:250]
            tf=folder/'tasks';bounds=folder/'bounds';output=folder/'batch.csv'
            tf.write_text(''.join(f'{k} {d} {w} {g.mask((b,k,d,w),h,best)&~valid[k,d,w]}\n' for b,k,d,w in batch))
            bounds.write_text(' '.join(str(best[i,l][0]) for i in range(4) for l in range(3)))
            output.unlink(missing_ok=True)
            with subprocess.Popen([str(exe),m,str(g.dataset(j['a'])),str(tf),str(output),str(bounds),'0']) as child:
                try:
                    while True:
                        try:rc=child.wait(timeout=15);break
                        except subprocess.TimeoutExpired:
                            if output.exists():
                                with output.open() as f:live=len({tuple(r.get(k) for k in ('heap_capacity','depth','width')) for r in csv.DictReader(f) if r.get('status') in ('ok','error')})
                                report(j,live)
                except BaseException:
                    child.kill();raise
            if rc:raise RuntimeError('runner failed; resume using same command')
            read_file(output,valid,best,h,m)
            if any(g.mask(v,h,best)&~valid[v[1:]] for v in batch):raise RuntimeError('Incomplete batch')
            saved=dest/f'batch_{time.time_ns()}.csv'
            shutil.copyfile(output,saved.with_suffix('.part'));os.replace(saved.with_suffix('.part'),saved)
            j['tasks']=[v for v in j['tasks'][len(batch):] if g.mask(v,h,best)&~valid[v[1:]]]
            timing[m][0]+=len(batch);timing[m][1]+=time.monotonic()-tick
            write_summary(m,jobs)
    report()
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:sys.exit('Stopped. Saved batches retained.')
