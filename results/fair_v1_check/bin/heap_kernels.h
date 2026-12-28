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
