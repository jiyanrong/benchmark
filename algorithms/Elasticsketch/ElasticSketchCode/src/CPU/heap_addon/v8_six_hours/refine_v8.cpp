// Exhaustive integer k,d,w runner with runtime-parameterized counterparts of
// CMHeap<4,K,D> and CountHeap<4,K,D>. Retains hash functions and heap rules.
// 64-bit MinGW/GCC logical-memory layout model validated separately.
#include <algorithm>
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
#include "common/BOBHash32.h"
namespace fs=std::filesystem;
using Key=std::array<uint8_t,4>;
using Clock=std::chrono::steady_clock;
static constexpr int64_t BUDGET=65536;
static constexpr double PHI[3]={0.001,0.003,0.005};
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
struct State {int k=0,d=0,w=0;uint64_t offset=0;uint64_t finished=0;};
static bool read_state(const fs::path& path,State& state){std::ifstream in(path);if(!in)return false;return bool(in>>state.k>>state.d>>state.w>>state.offset>>state.finished);}
static void save_state(const fs::path& path,const State& state){
  fs::path tmp=path;tmp+=".tmp";{std::ofstream out(tmp,std::ios::trunc);if(!out)throw std::runtime_error("checkpoint write failed");out<<state.k<<' '<<state.d<<' '<<state.w<<' '<<state.offset<<' '<<state.finished<<'\n';out.flush();if(!out)throw std::runtime_error("checkpoint flush failed");}
  // Rename over existing file reliably on MinGW/Windows.
  if(fs::exists(path))fs::remove(path);fs::rename(tmp,path);
}
static void write_header(std::ostream& o){o<<"algorithm,dataset,phi,memory_budget_kb,seed,heap_capacity,depth,width,cm_requested_bytes,memory_bytes,total_records,threshold,true_hh,predicted_hh,correct_hh,precision,recall,f1,aae,are,insert_ms,insert_mpps,hh_query_ms,query_repetitions,status,error,eligible_16kb,eligible_32kb,eligible_64kb\n";}
static uint64_t count_configs_cm(int64_t budget){
  uint64_t n=0;for(int k=2;32LL*k<budget;k++)for(int d=1;;d++){
    int64_t fixed=32LL*k+(k%2?40:64)+8+20LL*d;int64_t maxw=(budget-fixed)/(4LL*d);
    if(budget-fixed<4LL*d)break;n+=uint64_t(maxw);
  }return n;
}
static void run(const std::string& type,const std::string& path,const std::string& csv,bool resume,int max_configs,int query_reps,const std::string& candidates_path,const std::string& stopfile){
  bool cm=type=="cm";if(!cm&&type!="count")throw std::runtime_error("algorithm must be cm or count");
  std::unordered_map<std::string,uint32_t> exact;auto keys=load(path,exact);
  std::array<Truth,3> truths{};
  for(int t=0;t<3;t++){Truth x{PHI[t],uint32_t(std::ceil(PHI[t]*double(keys.size()))),0};for(const auto& v:exact)if(v.second>=x.threshold)++x.hh;truths[t]=x;}
  const std::string algo=cm?"CMHeap":"CountHeap";auto name=dataset_name(path);
  fs::path statefile(csv);statefile+=".checkpoint";
  State state{};if(resume){if(!read_state(statefile,state))throw std::runtime_error("resume=1 requires checkpoint; do not append blindly");if(!fs::exists(csv)||fs::file_size(csv)<state.offset)throw std::runtime_error("CSV shorter than checkpoint");fs::resize_file(csv,state.offset);}
  else {fs::remove(statefile);}
  std::ofstream out(csv,std::ios::binary|(resume?std::ios::app:std::ios::trunc));if(!out)throw std::runtime_error("cannot open output");
  out<<std::setprecision(12);if(!resume)write_header(out);
  uint64_t finished=state.finished, invalid=0,failed=0;
  auto begin=Clock::now();double last_report=0;
  std::cout<<"START algorithm="<<algo<<" rows_per_config=3 records="<<keys.size()<<" trueHH="<<truths[0].hh<<','<<truths[1].hh<<','<<truths[2].hh<<" FULL_INTEGER k>=2,d>=1,w>=1 budget=65536 query_repetitions="<<query_reps<<"\n"<<std::flush;
  std::ifstream candidates_file(candidates_path);if(!candidates_file)throw std::runtime_error("cannot read candidates file");
  std::vector<std::array<int,3>> candidates;int ck,cd,cw;
  while(candidates_file>>ck>>cd>>cw){if(ck<2||cd<1||cw<1)throw std::runtime_error("invalid candidate triple");candidates.push_back({ck,cd,cw});}
  if(candidates.empty())throw std::runtime_error("candidate manifest is empty");
  std::cout<<"CANDIDATES="<<candidates.size()<<" (bounded integer refinement, not complete enumeration)\n";
  for(size_t ix=0;ix<candidates.size();++ix){
        if(resume && ix<state.finished)continue;
        if(fs::exists(stopfile)){out.flush();save_state(statefile,State{0,0,0,uint64_t(out.tellp()),finished});std::cout<<"PAUSED_BY_STOPFILE finished="<<finished<<" csv="<<csv<<"\n"<<std::flush;return;}
        const int k=candidates[ix][0],d=candidates[ix][1],w=candidates[ix][2];
        double insert_ms=0,mpps=0;size_t memory=0;
        bool err=false;std::string error;
        std::vector<std::pair<Key,uint32_t>> ret;
        std::array<double,3> query_ms{};
        std::array<std::vector<std::pair<Key,uint32_t>>,3> preds;
        try{
          const auto t0=Clock::now();
          if(cm){
            RuntimeCM sketch(k,d,w);
            if(sketch.mem()>size_t(BUDGET))throw std::runtime_error("initial over budget");
            const auto ti=Clock::now();for(const auto& key:keys)sketch.insert(key);const auto te=Clock::now();
            insert_ms=std::chrono::duration<double,std::milli>(te-ti).count();memory=sketch.mem();
            if(memory>size_t(BUDGET))throw std::runtime_error("final over budget");
            for(int t=0;t<3;t++){
              sketch.hh(truths[t].threshold,preds[t]);
              auto q0=Clock::now();
              for(int r=0;r<query_reps;r++){sketch.hh(truths[t].threshold,ret);query_sink=query_sink+ret.size();}
              auto q1=Clock::now();query_ms[t]=std::chrono::duration<double,std::milli>(q1-q0).count()/query_reps;
            }
          }else{
            RuntimeCount sketch(k,d,w);memory=sketch.mem();if(memory>size_t(BUDGET))throw std::runtime_error("initial over budget");
            const auto ti=Clock::now();for(const auto& key:keys)sketch.insert(key);const auto te=Clock::now();
            insert_ms=std::chrono::duration<double,std::milli>(te-ti).count();memory=sketch.mem();
            if(memory>size_t(BUDGET))throw std::runtime_error("final over budget");
            for(int t=0;t<3;t++){
              sketch.hh(truths[t].threshold,preds[t]);
              auto q0=Clock::now();for(int r=0;r<query_reps;r++){sketch.hh(truths[t].threshold,ret);query_sink=query_sink+ret.size();}
              auto q1=Clock::now();query_ms[t]=std::chrono::duration<double,std::milli>(q1-q0).count()/query_reps;
            }
          }
          mpps=insert_ms>0?(keys.size()/insert_ms/1000.0):0;
        }catch(const std::exception& e){err=true;error=e.what();++failed;}
        for(int t=0;t<3;t++){
          std::unordered_map<std::string,uint32_t> pred;
          if(!err)for(auto& p:preds[t])pred[keystr(p.first)]=p.second;
          size_t correct=0;double ae=0,re=0;
          if(!err)for(const auto& kv:pred){auto it=exact.find(kv.first);if(it!=exact.end()&&it->second>=truths[t].threshold){++correct;double diff=std::abs(double(kv.second)-it->second);ae+=diff;re+=diff/it->second;}}
          double precision=pred.empty()?(truths[t].hh==0?1:0):double(correct)/pred.size();
          double recall=truths[t].hh?double(correct)/truths[t].hh:1;
          double f1=(precision+recall)?2*precision*recall/(precision+recall):0;
          out<<algo<<','<<name<<','<<truths[t].phi<<",64,13,"<<k<<','<<d<<','<<w<<','<<4LL*d*w<<','<<memory<<','<<keys.size()<<','<<truths[t].threshold<<','<<truths[t].hh<<','<<pred.size()<<','<<correct<<',';
          if(err)out<<",,,,,,"; // precision,recall,f1,aae,are,insert_ms
          else {out<<precision<<','<<recall<<','<<f1<<',';if(correct)out<<ae/correct<<','<<re/correct;else out<<',';out<<','<<insert_ms;}
          out<<','<<(err?0:mpps)<<','<<(err?0:query_ms[t])<<','<<query_reps<<','<<(err?"error":"ok")<<','<<error<<','<<(memory<=16384&&!err)<<','<<(memory<=32768&&!err)<<','<<(!err)<<'\n';
        }
        ++finished;
        {out.flush();State newstate{k,d,w,uint64_t(out.tellp()),finished};save_state(statefile,newstate);}
        double elapsed=std::chrono::duration<double>(Clock::now()-begin).count();
        if(finished<=3 || elapsed-last_report>=10){last_report=elapsed;double rate=(finished-state.finished)/std::max(elapsed,1e-6);std::cout<<"progress="<<finished<<" k="<<k<<" d="<<d<<" w="<<w<<" memory="<<memory<<" failures="<<failed<<" configs/s="<<std::fixed<<std::setprecision(2)<<rate<<" elapsed_s="<<int(elapsed);if(rate>0)std::cout<<" ETA_s="<<int64_t((candidates.size()-finished)/rate);std::cout<<"\n"<<std::flush;}
        if(max_configs>0 && finished-state.finished>=uint64_t(max_configs)){
          out.flush();save_state(statefile,State{k,d,w,uint64_t(out.tellp()),finished});std::cout<<"PAUSED finished="<<finished<<" csv="<<csv<<" resume with 1\n";return;
        }
  }
  out.flush();std::cout<<"DONE algorithm="<<algo<<" finished="<<finished<<" failures="<<failed<<" csv="<<csv<<"\n";
  fs::remove(statefile);
}
int main(int argc,char** argv){try{
  if(argc!=9){std::cerr<<"Usage: refine_v8.exe <cm|count> <data.dat> <output.csv> <resume:0|1> <max_configs:0=ALL> <query_repetitions> <manifest.txt> <stopfile>\n";return 2;}
  int m=std::stoi(argv[5]),reps=std::stoi(argv[6]);if(m<0||reps<1)throw std::runtime_error("invalid max_configs or repetitions");
  run(argv[1],argv[2],argv[3],std::stoi(argv[4])!=0,m,reps,argv[7],argv[8]);
  return 0;
}catch(const std::exception& e){std::cerr<<"ERROR "<<e.what()<<'\n';return 1;}}
