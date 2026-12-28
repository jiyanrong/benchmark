// One fresh worker per seed and configuration. No ground truth in the worker.
#include <bits/stdc++.h>
using namespace std;
using Id = uint32_t;
using Result = vector<pair<Id,int>>;
static_assert(sizeof(int)==4);
static Id key4(const void *p) { Id k; memcpy(&k,p,4); return k; }
struct Trial { int a,b,c; uint32_t seed; int phi; }; // phi in 1/10000

#if defined(LOCK_STABLE)
#include "BOBHASH64.h"
#include "hash.h"
// SplitMix64, rejection removes modulo bias, including when V*S exceeds INT_MAX.
struct Random64 {
    uint64_t state;
    uint64_t next() {
        uint64_t x=(state+=0x9e3779b97f4a7c15ULL);
        x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;
        x=(x^(x>>27))*0x94d049bb133111ebULL;
        return x^(x>>31);
    }
    bool one_in(uint64_t n) {
        uint64_t r;
        do { r=next(); } while (r < (-n)%n);
        return r%n==0;
    }
};
struct Cell {Id id; int v;};
using Row = array<Cell,6>;
static void raise_cell(Row& row, int j, Id id) {
    row[j]={id,row[j].v+1};
    while(j<5 && row[j].v>row[j+1].v) {
        swap(row[j],row[j+1]); ++j;
    }
}
static bool unlocked(int v, uint64_t seen, int phi, int L10) {
    return uint64_t(v)*100000 < seen*phi*L10;
}
static void heavy(const vector<Id>& keys, Trial t, Result& out) {
    vector<Row> table(t.a);
    BOBHash64 hash((1005u+t.seed-13u+MAX_PRIME64)%MAX_PRIME64);
    Random64 rng{t.seed};
    uint64_t seen=0;
    for(Id id:keys) {
        ++seen;
        char key[14]={}; memcpy(key,&id,4); key[13]='0';
        Row& row=table[hash.run(key,14)%t.a];
        int j=5;
        while(j>=0 && row[j].v && row[j].id!=id) --j;
        if(j>=0) raise_cell(row,j,id);
        else if(unlocked(row[0].v,seen,t.phi,t.b) && rng.one_in(row[0].v+1))
            raise_cell(row,0,id);
    }
    for(auto& r:table) for(auto e:r) if(e.v) out.emplace_back(e.id,e.v);
}
static uint64_t denominator(int v,int s) { return uint64_t(v)*s+1; }
static void stable(const vector<Id>& keys, Trial t, Result& out) {
    struct Slot {Id key; int v,s;};
    vector<Slot> table(t.a*t.b);
    Random64 rng{t.seed};
    vector<uint64_t> hardener(t.a);
    for(auto &h:hardener) h=rng.next();
    for(uint64_t key:keys) {
        Slot* low=nullptr;
        for(int i=0;i<t.a;++i) {
            auto& x=table[i*t.b+MurmurHash64A(&key,8,hardener[i])%t.b];
            if(!x.v || x.key==key) {
                x.key=Id(key); ++x.v; ++x.s; low=nullptr; break;
            }
            if(!low || x.v<low->v) low=&x;
        }
        if(low && rng.one_in(denominator(low->v,low->s)) && --low->v==0)
            *low={Id(key),1,max(0,low->s-1)};
    }
    for(auto& x:table) if(x.v) out.emplace_back(x.key,x.v);
}
static void check() {
    Row row{};
    for(int j=5;j>=0;--j) raise_cell(row,j,j);
    raise_cell(row,0,0); raise_cell(row,0,1);
    assert(row[0].v==1 && row[4].v==2 && row[5].v==2);
    assert(unlocked(1,30000,1,5) && !unlocked(1,20000,1,5));
    assert(denominator(70000,70000)==4900000001ULL);
}
#elif defined(WAVE)
#include "Waving.h"
using Wave=WavingSketch<8,1,4>;
static void check() {
    Wave::Bucket bucket{}; bool empty=false;
    for(int i=0;i<8;++i){bucket.counters[i]=-5;memcpy(bucket.items[i].str,&i,4);}
    Data<4> x; Id key=99; memcpy(x.str,&key,4);
    bucket.incast[0]=9*COUNT[x.Hash(19)&1];
    bucket.Insert(x,19,17,empty);
    assert(bucket.counters[0]==10 && sizeof(bucket.incast[0])==4);
}
#elif defined(ELASTIC)
static unsigned light_seed;
#define ELASTIC_SEED light_seed
#include "RuntimeElasticSketch.h"
static void check() {
    RuntimeHeavyPart h(1); uint8_t dst[4]; uint32_t evicted=0;
    for(Id i=1;i<=7;++i) for(int j=0;j<7;++j) h.insert((uint8_t*)&i,dst,evicted);
    Id zero=0;
    for(int i=1;i<56;++i) assert(h.insert((uint8_t*)&zero,dst,evicted)==2);
    assert(h.insert((uint8_t*)&zero,dst,evicted)==1 && evicted==7);
    assert(h.query((uint8_t*)&zero)==0x80000001u);
}
#elif defined(SPACE)
#include "space-saving.h"
#elif defined(HEAPS)
#include "heap_kernels.h"
template<class H> static void run_heap(H& h,const vector<Id>& keys,Result& out) {
    for(auto id:keys) {Key key; memcpy(key.data(),&id,4); h.insert(key);}
    vector<pair<Key,uint32_t>> pairs; h.hh(1,pairs);
    for(auto& p:pairs) out.emplace_back(key4(p.first.data()),p.second);
}
#endif

int main(int argc,char** argv) try {
    if(argc==2 && string(argv[1])=="--check") {
#if defined(LOCK_STABLE) || defined(WAVE) || defined(ELASTIC)
        check();
#endif
        return 0;
    }
    if(argc!=8) return 2;
    string name=argv[1];
    Trial t{stoi(argv[3]),stoi(argv[4]),stoi(argv[5]),uint32_t(stoul(argv[6])),stoi(argv[7])};
    ifstream f(argv[2],ios::binary|ios::ate);
    auto n=streamoff(f.tellg());
    if(n<=0 || n%4 || n/4>100000000) throw runtime_error("bad key stream");
    vector<Id> keys(n/4); f.seekg(0);
    if(!f.read((char*)keys.data(),n)) throw runtime_error("read failed");
    Result out;
#if defined(LOCK_STABLE)
    if(name=="HeavyLocker") heavy(keys,t,out); else stable(keys,t,out);
#elif defined(WAVE)
    Wave wave(uint32_t(t.a),t.seed);
    for(Id id:keys){Data<4> k; memcpy(k.str,&id,4);wave.Init(k);}
    for(auto& p:wave.GetCandidates(1)) out.emplace_back(key4(p.first.str),p.second);
#elif defined(ELASTIC)
    light_seed=t.seed;
    RuntimeElasticSketch es(t.a,t.b);
    for(Id id:keys) es.insert((uint8_t*)&id);
    vector<pair<string,int>> pairs; es.get_heavy_hitters(1,pairs);
    for(auto& p:pairs) out.emplace_back(key4(p.first.data()),p.second);
#elif defined(SPACE)
    SpaceSaving ss(t.a);
    for(Id id:keys) ss.Process(uint64_t(id)+1);
    for(size_t i=0;i<ss.map_->size_;++i) if(ss.map_->keys_[i]) {
        auto* item=ss.map_->values_[i];
        out.emplace_back(Id(item->element_-1),int(item->parent_->value_));
    }
#elif defined(HEAPS)
    if(name=="CMHeap") {
        RuntimeCM cm(t.a,t.b,t.c);
        for(int i=0;i<t.b;++i) cm.hashes[i].initialize((t.seed+37*i)%MAX_PRIME32);
        run_heap(cm,keys,out);
    } else {
        RuntimeCount ch(t.a,t.b,t.c);
        for(int i=0;i<t.b;++i) {
            ch.hash[i].initialize((t.seed+37*i)%MAX_PRIME32);
            ch.polar[i].initialize((t.seed+37*i+617)%MAX_PRIME32);
        }
        run_heap(ch,keys,out);
    }
#endif
    sort(out.begin(),out.end());
    for(auto& p:out) cout<<p.first<<' '<<p.second<<'\n';
} catch(const exception& e) {cerr<<e.what()<<endl; return 1;}
