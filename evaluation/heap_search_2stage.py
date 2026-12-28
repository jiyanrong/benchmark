#!/usr/bin/env python3
"""WSL, project/evaluation. Serial CMHeap then CountHeap per stage.
Runtime kernels from grid_CMH_CH_截止版. Strict > phi*N, logical bytes,
not RSS. Finite grid only. Results across different runtimes require validation.
"""
import argparse, csv, hashlib, json, math, os, subprocess, tempfile, time
from collections import Counter
from pathlib import Path

PHIS = (0.0001, 0.0002, 0.0005, 0.001)
TIERS = (0.50, 0.70, 0.95)
ALPHAS = ('0.3','0.5','0.6','0.9','1.5','2.1','2.5','3.0')
BUDGET = 65536
INF = 1 << 60
# Deliberately bounded grid. Independent of measured accuracy.

import fcntl, datetime, shutil
CPP=r'''#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>
#include "BOBHash32.h"
namespace fs=std::filesystem;
using Key=std::array<uint8_t,4>;
using Clock=std::chrono::steady_clock;
static constexpr int64_t BUDGET=65536;
static constexpr double PHI[4]={0.0001,0.0002,0.0005,0.001};
static volatile uint64_t query_sink=0;
static std::string keystr(const Key& k){return std::string(reinterpret_cast<const char*>(k.data()),4);}
struct Count {Key key{}; int count=0;};
struct ChKV{Key key{};uint32_t value=0;bool occupied=false;};
static_assert(sizeof(ChKV)==12);
struct RuntimeCM {
  int k,d,w; int size=0;
  std::vector<Count> heap;
  std::vector<int> cm;
  std::vector<BOBHash32> hashes;
  std::vector<ChKV> tab;
  BOBHash32 ha,hb;
  RuntimeCM(int kk,int dd,int ww):k(kk),d(dd),w(ww),heap(k),cm(size_t(d)*w),tab(size_t(k/2)*4),ha(211),hb(397){
    hashes.reserve(d);for(int i=0;i<d;i++)hashes.emplace_back(uint32_t((13LL+37LL*i)%MAX_PRIME32));
  }
  size_t mem()const{return size_t(32)*k+((k%2)==0?64:40)+size_t(20)*d+8+size_t(4)*d*w;}
  size_t bucket(const Key& key,int side){return size_t((side?hb:ha).run(reinterpret_cast<const char*>(key.data()),4)) % (k/2);}
  ChKV* find(const Key& key){for(int s=0;s<2;s++){size_t b=bucket(key,s)*4;for(int j=0;j<4;j++)if(tab[b+j].occupied&&tab[b+j].key==key)return &tab[b+j];}return nullptr;}
  bool put(const Key& key,uint32_t val,int from=-1,int remain=5){
    if(!remain)return false;
    size_t hv[2]={bucket(key,0),bucket(key,1)};
    for(int s=0;s<2;s++)if(s!=from)for(int j=0;j<4;j++){auto &e=tab[hv[s]*4+j];if(!e.occupied){e.key=key;e.value=val;e.occupied=true;return true;}}
    for(int s=0;s<2;s++)if(s!=from)for(int j=0;j<4;j++){auto &e=tab[hv[s]*4+j];if(put(e.key,e.value,s,remain-1)){e.key=key;e.value=val;e.occupied=true;return true;}}
    return false;
  }
  uint32_t& at(const Key& key){auto* p=find(key);if(p)return p->value;if(!put(key,0))throw std::logic_error("CM CuckooHash table full");p=find(key);if(!p)throw std::logic_error("CM Cuckoo insert missing");return p->value;}
  void erase(const Key& key){auto* p=find(key);if(p)p->occupied=false;}
  void sw(int a,int b){std::swap(heap[a],heap[b]);std::swap(at(heap[a].key),at(heap[b].key));}
  void down(int i){while(i<size/2){int best=i,l=i*2+1,r=i*2+2;if(l<size&&heap[l].count<heap[best].count)best=l;if(r<size&&heap[r].count<heap[best].count)best=r;if(best==i)break;sw(i,best);i=best;}}
  void up(int i){while(i>0){int p=(i-1)/2;if(heap[p].count<=heap[i].count)break;sw(i,p);i=p;}}
  void insert(const Key& key){
    int ans=1<<30;
    for(int i=0;i<d;i++){int idx=int(hashes[i].run(reinterpret_cast<const char*>(key.data()),4)%w);int &v=cm[size_t(i)*w+idx];++v;ans=std::min(ans,v);}
    auto* index=find(key);
    if(index){int pos=int(index->value);++heap[pos].count;down(pos);}
    else if(size<k){heap[size]={key,ans};at(key)=uint32_t(size);++size;up(size-1);}
    else if(ans>heap[0].count){erase(heap[0].key);heap[0]={key,ans};at(key)=0;down(0);}
  }
  void hh(uint32_t threshold,std::vector<std::pair<Key,uint32_t>>& ret)const{ret.clear();for(int i=0;i<k;i++)if(heap[i].count>=int(threshold))ret.emplace_back(heap[i].key,uint32_t(heap[i].count));}
};
struct RuntimeCount {
  int k,d,w,size=0;
  std::vector<std::pair<int,std::string>> heap;
  std::vector<int> cm;
  std::vector<BOBHash32> hash,polar;
  std::unordered_map<std::string,uint32_t> ht;
  std::vector<int> ans;
  RuntimeCount(int kk,int dd,int ww):k(kk),d(dd),w(ww),heap(k),cm(size_t(d)*w),ans(d){
    std::srand(13);hash.reserve(d);polar.reserve(d);
    for(int i=0;i<d;i++){hash.emplace_back(uint32_t(std::rand()%MAX_PRIME32));polar.emplace_back(uint32_t(std::rand()%MAX_PRIME32));}
  }
  size_t mem()const{
    // sizeof(CountHeap<4,k,d>) = 40k+104+24d (GCC x64)
    return size_t(40)*k+104+size_t(24)*d+size_t(4)*d*w+size_t(8)*d+
      ht.bucket_count()*sizeof(void*)+ht.size()*(sizeof(typename decltype(ht)::value_type)+sizeof(void*));
  }
  void sw(int a,int b){std::swap(heap[a],heap[b]);std::swap(ht.at(heap[a].second),ht.at(heap[b].second));}
  void down(int i){while(i<size/2){int best=i,l=i*2+1,r=i*2+2;if(l<size&&heap[l]<heap[best])best=l;if(r<size&&heap[r]<heap[best])best=r;if(best==i)break;sw(i,best);i=best;}}
  void up(int i){while(i>0){int p=(i-1)/2;if(heap[p]<=heap[i])break;sw(i,p);i=p;}}
  void insert(const Key& key){
    const auto* s=reinterpret_cast<const char*>(key.data());
    for(int i=0;i<d;i++){
      int idx=int(hash[i].run(s,4)%w);int pol=int(polar[i].run(s,4)%2);
      int& v=cm[size_t(i)*w+idx];v+=pol?1:-1;ans[i]=pol?v:-v;
    }
    std::sort(ans.begin(),ans.end());
    int v=(d%2)?ans[d/2]:(ans[d/2]+ans[d/2-1])/2;v=std::max(v,1);
    std::string name(s,4);
    auto it=ht.find(name);
    if(it!=ht.end()){int ix=int(it->second);++heap[ix].first;down(ix);}
    else if(size<k){heap[size]={v,name};ht[name]=uint32_t(size);++size;up(size-1);}
    else if(v>heap[0].first){ht.erase(heap[0].second);heap[0]={v,name};ht[name]=0;down(0);}
  }
  void hh(uint32_t threshold,std::vector<std::pair<Key,uint32_t>>& ret)const{
    ret.clear();for(int i=0;i<k;i++)if(heap[i].first>=int(threshold)){
      Key key{};std::memcpy(key.data(),heap[i].second.data(),std::min(size_t(4),heap[i].second.size()));ret.emplace_back(key,uint32_t(heap[i].first));
    }
  }
};
struct Truth{double phi;uint32_t threshold;size_t hh;};
static std::vector<Key> load(const std::string& path,std::unordered_map<std::string,uint32_t>& exact){
  std::ifstream in(path,std::ios::binary|std::ios::ate);if(!in)throw std::runtime_error("DAT cannot open");
  auto bytes=in.tellg();if(bytes<=0||bytes%13!=0)throw std::runtime_error("DAT invalid length (expected 13B records)");
  size_t n=size_t(bytes/13);std::vector<Key> keys;keys.reserve(n);in.seekg(0);char raw[13];
  for(size_t i=0;i<n;i++){if(!in.read(raw,13))throw std::runtime_error("truncated DAT");Key key{};std::memcpy(key.data(),raw,4);keys.push_back(key);++exact[std::string(raw,4)];}
  return keys;
}
static std::string dataset_name(const std::string& path){return fs::path(path).stem().string();}

struct Task {int k,d,w;unsigned mask;};
static void output_header(std::ostream& out){out<<"algorithm,dataset,phi,seed,heap_capacity,depth,width,cm_requested_bytes,memory_bytes,memory_model,total_records,threshold,true_hh,predicted_hh,correct_hh,precision,recall,f1,aae,are,insert_mpps,hh_query_ms,status,error\n";}
static void run_tasks(int argc,char**argv){
  if(argc!=7)throw std::runtime_error("usage: runner <cm|count> <data.dat> <tasks.tsv> <out.csv> <bounds.tsv> <append 0|1>");
  std::string kind=argv[1],data=argv[2],taskfile=argv[3],output=argv[4],boundsfile=argv[5];
  bool append=std::stoi(argv[6])!=0;
  bool cm=(kind=="cm");if(!cm&&kind!="count")throw std::runtime_error("invalid kind");
  std::unordered_map<std::string,uint32_t> exact;auto keys=load(data,exact);
  std::array<Truth,4> truths{};
  for(int t=0;t<4;t++){Truth v{PHI[t],uint32_t(std::floor(PHI[t]*double(keys.size())))+1,0};
    for(auto& item:exact)if(item.second>=v.threshold)++v.hh;truths[t]=v;}
  std::ifstream tasks(taskfile);if(!tasks)throw std::runtime_error("cannot open tasks");
  std::ifstream bounds(boundsfile);if(!bounds)throw std::runtime_error("cannot open bounds");
  std::array<std::array<uint64_t,3>,4> best{};
  for(int t=0;t<4;t++)for(int j=0;j<3;j++)bounds>>best[t][j];
  auto tiers=std::array<double,3>{.5,.7,.95};
  std::ofstream out(output,append?std::ios::app:std::ios::trunc);if(!out)throw std::runtime_error("cannot open result CSV");
  if(!append)output_header(out);out<<std::setprecision(14);
  size_t attempted=0,queried=0,failures=0,skipped=0;auto started=Clock::now();
  auto name=dataset_name(data);
  std::cout<<"START "<<(cm?"CMHeap":"CountHeap")<<" dataset="<<name<<" records="<<keys.size()<<" true_hh="<<truths[0].hh<<','<<truths[1].hh<<','<<truths[2].hh<<','<<truths[3].hh<<std::endl;
  Task task{};
  while(tasks>>task.k>>task.d>>task.w>>task.mask){
    uint64_t lower= cm ? uint64_t(32)*task.k+(task.k%2?40:64)+8+20*task.d+uint64_t(4)*task.d*task.w
      : uint64_t(40)*task.k+104+32*task.d+8+uint64_t(4)*task.d*task.w;
    unsigned mask=0;
    for(int t=0;t<4;t++)if((task.mask>>t)&1){
      if(!truths[t].hh)continue;
      for(int j=0;j<3;j++)if(task.k>=int(std::ceil(tiers[j]*truths[t].hh))&&lower<best[t][j]){mask|=1u<<t;break;}
    }
    if(!mask){++skipped;continue;}
    ++attempted;
    double mpps=0;size_t memory=0;std::string error;
    std::array<std::vector<std::pair<Key,uint32_t>>,4> preds;
    std::array<double,4> qms{};
    try{
      if(cm){
        RuntimeCM sketch(task.k,task.d,task.w);memory=sketch.mem();
        if(memory>BUDGET)throw std::runtime_error("initial over budget");
        auto ti=Clock::now();for(auto& key:keys)sketch.insert(key);auto te=Clock::now();
        mpps=double(keys.size())/std::max(std::chrono::duration<double>(te-ti).count(),1.e-12)/1.e6;
        memory=sketch.mem();if(memory>BUDGET)throw std::runtime_error("final over budget");
        for(int t=0;t<4;t++)if((mask>>t)&1){auto tq=Clock::now();sketch.hh(truths[t].threshold,preds[t]);qms[t]=std::chrono::duration<double,std::milli>(Clock::now()-tq).count();}
      }else{
        RuntimeCount sketch(task.k,task.d,task.w);memory=sketch.mem();
        if(memory>BUDGET)throw std::runtime_error("initial over budget");
        auto ti=Clock::now();for(auto& key:keys)sketch.insert(key);auto te=Clock::now();
        mpps=double(keys.size())/std::max(std::chrono::duration<double>(te-ti).count(),1.e-12)/1.e6;
        memory=sketch.mem();if(memory>BUDGET)throw std::runtime_error("final over budget");
        for(int t=0;t<4;t++)if((mask>>t)&1){auto tq=Clock::now();sketch.hh(truths[t].threshold,preds[t]);qms[t]=std::chrono::duration<double,std::milli>(Clock::now()-tq).count();}
      }
    }catch(const std::exception& e){error=e.what();++failures;}
    for(int t=0;t<4;t++)if((mask>>t)&1){
      std::unordered_map<std::string,uint32_t> pred;
      if(error.empty())for(auto& item:preds[t])pred[keystr(item.first)]=item.second;
      size_t correct=0;double abs=0,rel=0;
      if(error.empty())for(auto& item:pred){auto it=exact.find(item.first);if(it!=exact.end()&&it->second>=truths[t].threshold){
        ++correct;double delta=std::abs(double(item.second)-it->second);abs+=delta;rel+=delta/it->second;}}
      double p=pred.empty()?(truths[t].hh?0:1):double(correct)/pred.size();
      double r=truths[t].hh?double(correct)/truths[t].hh:1;
      double f1=p+r?2*p*r/(p+r):0;
      out<<(cm?"CMHeap":"CountHeap")<<','<<name<<','<<truths[t].phi<<",13,"<<task.k<<','<<task.d<<','<<task.w<<','<<4LL*task.d*task.w<<','<<memory<<",logical_estimate,"<<keys.size()<<','<<truths[t].threshold<<','<<truths[t].hh<<','<<pred.size()<<','<<correct<<',';
      if(error.empty())out<<p<<','<<r<<','<<f1<<','<<(correct?abs/correct:0)<<','<<(correct?rel/correct:0)<<','<<mpps<<','<<qms[t]<<",ok,";
      else out<<",,,,,,,error,"<<error;
      out<<'\n';++queried;
      if(error.empty())for(int j=0;j<3;j++)if(p>=tiers[j]&&r>=tiers[j])best[t][j]=std::min(best[t][j],uint64_t(memory));
    }
    out.flush();
    if(attempted<=3||attempted%100==0){auto seconds=std::chrono::duration<double>(Clock::now()-started).count();
      std::cout<<"progress="<<attempted<<" k="<<task.k<<" d="<<task.d<<" w="<<task.w<<" lower="<<lower<<" memory="<<memory<<" failures="<<failures<<" rate="<<attempted/std::max(seconds,1e-9)<<"/s"<<std::endl;}
  }
  std::cout<<"BATCH_DONE attempted="<<attempted<<" queried_rows="<<queried<<" failed="<<failures<<" skipped="<<skipped<<std::endl;
}
int main(int argc,char**argv){try{
if(argc==2 && std::string(argv[1])=="--index"){
  std::unordered_map<std::string,uint32_t> m;
  for(int i=0;i<=2048;++i){
    if(i)m[std::to_string(i)]=0;
    std::cout<<m.bucket_count()*sizeof(void*)+m.size()*(sizeof(decltype(m)::value_type)+sizeof(void*))<<"\n";
  }
  return 0;
}
run_tasks(argc,argv);return 0;}catch(const std::exception& e){std::cerr<<"ERROR "<<e.what()<<std::endl;return 1;}}
'''
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/NEW_ZIPF_3LEVEL/HEAP_TWO_STAGE_V1'
KINDS=('cm','count')
names={'cm':'CMHeap','count':'CountHeap'}
keys=[(m,a) for m in KINDS for a in ALPHAS]
def dataset(a):return ROOT/f'datasets/converted/zipf_{a}_2m.dat'
def base(m,k,d,distinct):
    if m=='cm':return 32*k+(40 if k%2 else 64)+8+20*d
    return 40*k+104+32*d+INDEX[min(k,distinct)]
def grid(m,h,n,centers=None):
    ks=set(range(2,65))|set(range(65,257,8))|set(range(257,1025,32))|set(range(1025,2049,64))|{256,1024,2048}
    for v in h:
        for t in TIERS:
            k=math.ceil(v*t);ks.update(range(k-4,k+5))
    ws=list(range(1,17))
    while ws[-1]<16384:ws.append(round(ws[-1]*1.25))
    lo=max(2,min((math.ceil(v*.5) for v in h if v),default=3000))
    ranges={}
    if centers is not None:
        for _,k0,d0,w0 in centers:
            for k in range(max(lo,k0-16),min(2048,k0+16)+1):
                ranges.setdefault(k,[]).append(((9*w0+9)//10,11*w0//10))
        ks=ranges
    for k in sorted(ks):
        if not lo<=k<=2048:continue
        for d in range(1,9):
            b=base(m,k,d,n);mx=(BUDGET-b)//(4*d)
            if mx<1:continue
            if centers is None:widths={w for w in ws if w<=mx}|{mx}
            else:widths={w for l,r in ranges[k] for w in range(l,min(mx,r)+1)}
            for w in widths:yield (b+4*d*w,k,d,w)
def atomic(p,s):
    tmp=p.with_suffix('.tmp');tmp.write_text(s,encoding='utf8');os.replace(tmp,p)
def ingest(file,best,done,h):
    with file.open(newline='') as f:
        for row in csv.DictReader(f):
            i=PHIS.index(float(row['phi']))
            assert int(row['true_hh'])==h[i]
            k,d,w=[int(row[z]) for z in ('heap_capacity','depth','width')]
            done.add((k,d,w))
            if row['status']!='ok':continue
            mem=int(row['memory_bytes'])
            if mem>BUDGET:continue
            for j,t in enumerate(TIERS):
                if min(float(row['precision']),float(row['recall']))>=t:
                    best[i,j]=min(best[i,j],(mem,k,d,w))
def mask(row,h,best):
    mem,k,d,w=row
    return sum(1<<i for i,v in enumerate(h) if v and any(k>=math.ceil(v*t) and mem<best[i,j][0] for j,t in enumerate(TIERS)))
def main():
    global INDEX
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--configs',type=int,default=500)
    args=ap.parse_args()
    if args.configs<1:ap.error('configs must be positive')
    hdr=ROOT/'algorithms/Elasticsketch/ElasticSketchCode/src/CPU/heap_addon/common'
    if not (hdr/'BOBHash32.cpp').exists():
        choices=list((ROOT/'algorithms').glob('**/heap_addon/common/BOBHash32.cpp'))
        if len(choices)!=1:raise SystemExit(f'Check BOBHash32.cpp in {hdr}')
        hdr=choices[0].parent
    for a in ALPHAS:
        if not dataset(a).exists() or dataset(a).stat().st_size!=26000000:raise SystemExit(f'Expected 2M x 13 bytes: {dataset(a)}')
    OUT.mkdir(parents=True,exist_ok=True)
    lock=(OUT/'run.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('Already running')
    tmp=tempfile.TemporaryDirectory(dir='/tmp')
    folder=Path(tmp.name);exe=folder/'runner'
    (folder/'runner.cpp').write_text(CPP)
    subprocess.run(['g++','-O2','-std=c++17','-march=native','-I',str(hdr),str(folder/'runner.cpp'),str(hdr/'BOBHash32.cpp'),'-o',str(exe)],check=True)
    INDEX=list(map(int,subprocess.check_output([str(exe),'--index']).split()))
    assert len(INDEX)==2049
    facts={};sig=hashlib.sha256(Path(__file__).read_bytes()+repr(INDEX).encode()+(hdr/'BOBHash32.cpp').read_bytes()+(hdr/'BOBHash32.h').read_bytes())
    for a in ALPHAS:
        raw=dataset(a).read_bytes();sig.update(raw)
        freq=Counter(raw[i:i+4] for i in range(0,len(raw),13))
        facts[a]=(tuple(sum(c>p*2000000 for c in freq.values()) for p in PHIS),len(freq))
        del freq,raw
        print('Zipf',a,'true HH',facts[a][0])
    stamp=OUT/'input.sha256'
    if stamp.exists() and stamp.read_text()!=sig.hexdigest():raise SystemExit('Input or code changed. Do not mix results.')
    if not args.run:
        for m,a in keys:print(names[m],a,'coarse grid',sum(1 for _ in grid(m,*facts[a])))
        return
    atomic(stamp,sig.hexdigest())
    statefile=OUT/'progress.json'
    state=json.loads(statefile.read_text())['jobs'] if statefile.exists() else {}
    jobs=[(phase,m,a) for phase in ('coarse','fine') for m,a in keys]
    def title(job):return '_'.join(job)
    def report():
        done=sum(state.get(title(j),{}).get('finished',False) for j in jobs)
        pct=sum(state.get(title(j),{}).get('fraction',0) for j in jobs)*100/32
        seconds=0
        for j in jobs:
            x=state.get(title(j),{})
            if x.get('finished'):continue
            pool=[state[title(q)]['seconds'] for q in jobs if q[:2]==j[:2] and state.get(title(q),{}).get('finished')]
            default=state.get(title(('coarse',j[1],j[2])),{}).get('initial',0)
            if not default:
                default=est[j[1],j[2]]
            speed=[state[title(q)] for q in jobs if q[1]==j[1] and title(q) in state]
            rate=(sum(v['saved'] for v in speed)+100)/(sum(v['seconds'] for v in speed)+100/(9 if j[1]=='cm' else 8))
            seconds+=x['pending']/rate if 'pending' in x else (sum(pool)/len(pool) if pool else default/rate)
        now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        info=dict(current=title(job),finished=done,total=32,progress=round(pct,4),eta_hours=round(seconds/3600,2),finish_Beijing=str((now+datetime.timedelta(seconds=seconds)).replace(microsecond=0)),updated=str(now.replace(microsecond=0)),jobs=state)
        atomic(statefile,json.dumps(info,indent=2))
        print(f"{title(job)} | {done}/32 | {pct:.3f}% | rough ETA {seconds/3600:.2f} h | {info['finish_Beijing']}")
    est={(m,a):sum(1 for _ in grid(m,*facts[a])) for m,a in keys}
    for job in jobs:
        phase,m,a=job;label=title(job)
        if state.get(label,{}).get('finished'):continue
        h,n=facts[a];done=set();best={(i,j):(INF,0,0,0) for i in range(4) for j in range(3)}
        dest=OUT/names[m]/('Zipf_'+a);dest.mkdir(parents=True,exist_ok=True)
        for p in sorted(dest.glob('coarse_*.csv')):ingest(p,best,done,h)
        centers=None if phase=='coarse' else {v for v in best.values() if v[0]<INF}
        if centers is not None:
            for p in sorted(dest.glob('fine_*.csv')):ingest(p,best,done,h)
        tasks=sorted(v for v in grid(m,h,n,centers) if v[1:] not in done and mask(v,h,best))
        x=state.setdefault(label,dict(initial=len(tasks),saved=0,seconds=0))
        x['pending']=len(tasks);report()
        while tasks:
            tick=time.monotonic()
            batch=tasks[:args.configs];tasks=tasks[len(batch):]
            tf=folder/'tasks';bounds=folder/'bounds';output=folder/'batch.csv'
            tf.write_text(''.join(f'{k} {d} {w} {mask((b,k,d,w),h,best)}\n' for b,k,d,w in batch))
            bounds.write_text(' '.join(str(best[i,j][0]) for i in range(4) for j in range(3)))
            subprocess.run([str(exe),m,str(dataset(a)),str(tf),str(output),str(bounds),'0'],check=True)
            previous=best.copy();old=len(done);ingest(output,best,done,h)
            if len(done)==old:raise RuntimeError('No rows in batch')
            saved=dest/f'{phase}_{time.time_ns()}.csv'
            shutil.copyfile(output,saved.with_suffix('.part'));os.replace(saved.with_suffix('.part'),saved)
            if previous!=best:tasks=[v for v in tasks if mask(v,h,best)]
            x['saved']+=len(done)-old;x['seconds']+=time.monotonic()-tick
            x.update(pending=len(tasks),fraction=min(.999,(1-len(tasks)/max(1,x['initial']))))
            report()
        lines=['algorithm,dataset,phi,level,true_hh,best_memory_bytes,heap_capacity,depth,width,status']
        for (i,j),v in best.items():
            status='NO_TRUE_HH' if not h[i] else 'FOUND_IN_GRID' if v[0]<INF else 'NO_VALID_HIT_IN_GRID'
            values=','.join(map(str,v)) if v[0]<INF else ',,,'
            lines.append(f'{names[m]},Zipf_{a},{PHIS[i]},{TIERS[j]},{h[i]},{values},{status}')
        atomic(dest/f'summary-{phase}.csv','\n'.join(lines)+'\n')
        x.update(finished=True,fraction=1,pending=0);report()
    for m in KINDS:
        rows=[]
        for a in ALPHAS:
            block=(OUT/names[m]/('Zipf_'+a)/'summary-fine.csv').read_text().splitlines()
            rows.extend(block[1:] if rows else block)
        atomic(OUT/(names[m]+'_summary.csv'),'\n'.join(rows)+'\n')
    atomic(OUT/'COMPLETE.txt','32/32. Summaries written.')
    print('ALL DONE',OUT)
if __name__=='__main__':main()
