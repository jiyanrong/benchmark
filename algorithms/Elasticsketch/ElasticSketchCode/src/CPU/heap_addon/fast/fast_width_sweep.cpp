// Fast width sweep over one fixed (HEAP_KIND, HEAP_CAPACITY, HASH_ROWS).
// Uses independent fresh author-derived sketches for every exact integer width.
// Dataset and exact truth computed once; three phi queries use the same inserted sketch.
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
#ifndef HEAP_KIND
#define HEAP_KIND 1
#endif
#ifndef HEAP_CAPACITY
#define HEAP_CAPACITY 80
#endif
#ifndef HASH_ROWS
#define HASH_ROWS 3
#endif
#if HEAP_KIND == 1
#include "../CMHeap/CMHeap.h"
template<int K,int D> using Sketch=CMHeap<4,K,D>;
#else
#include "../CountHeap/CountHeap.h"
template<int K,int D> using Sketch=CountHeap<4,K,D>;
#endif
static_assert(HEAP_CAPACITY >= 2 && HASH_ROWS > 0,"invalid constants");
using S=Sketch<HEAP_CAPACITY,HASH_ROWS>;
using Clock=std::chrono::steady_clock;
static uint64_t mem(const S& s){
    uint64_t m=sizeof(s)+uint64_t(HASH_ROWS)*uint64_t(s.w)*sizeof(int);
#if HEAP_KIND == 1
    m+=uint64_t(HASH_ROWS+2)*sizeof(BOBHash32);
#else
    m+=uint64_t(2*HASH_ROWS)*sizeof(BOBHash32);
    m+=uint64_t(s.ht.bucket_count())*sizeof(void*);
    m+=uint64_t(s.ht.size())*(sizeof(typename decltype(s.ht)::value_type)+sizeof(void*));
#endif
    return m;
}
struct Truth{double phi;uint64_t cutoff;size_t hh;};
static std::vector<std::array<uint8_t,4>> read_keys(const std::string& path,std::unordered_map<std::string,uint32_t>& counts){
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    if(!in)throw std::runtime_error("cannot open data");
    const auto len=in.tellg();
    if(len<=0 || len%13!=0)throw std::runtime_error("DAT length must be positive multiple of 13");
    size_t n=static_cast<size_t>(len/13);
    std::vector<std::array<uint8_t,4>> keys;keys.reserve(n);counts.reserve(n/8+1);
    in.seekg(0);char buf[13];
    for(size_t i=0;i<n;i++){
        if(!in.read(buf,13))throw std::runtime_error("truncated DAT");
        std::array<uint8_t,4> a{};std::memcpy(a.data(),buf,4);
        keys.push_back(a);
        ++counts[std::string(buf,4)];
    }
    return keys;
}
static void write_header(std::ostream& out){out<<"algorithm,dataset,phi,memory_budget_kb,seed,heap_capacity,depth,width,cm_requested_bytes,memory_bytes,total_records,threshold,true_hh,predicted_hh,correct_hh,precision,recall,f1,aae,are,insert_mpps,hh_query_ms,status,error\n";}
static void write_row(std::ostream& out,const std::string& algo,const std::string& dataset,const Truth& t,size_t budget,int w,uint64_t memory,uint64_t total,size_t pred,size_t correct,double p,double r,double f1,double aae,double are,double mpps,double qms,const std::string& status,const std::string& err){
    out<<algo<<','<<dataset<<','<<t.phi<<','<<budget/1024<<",13,"<<HEAP_CAPACITY<<','<<HASH_ROWS<<','<<w<<','<<uint64_t(w)*HASH_ROWS*4<<','<<memory<<','<<total<<','<<t.cutoff<<','<<t.hh<<','<<pred<<','<<correct<<','<<p<<','<<r<<','<<f1<<','<<aae<<','<<are<<','<<mpps<<','<<qms<<','<<status<<','<<err<<'\n';
}
int main(int argc,char**argv){
  try{
    if(argc!=7){std::cerr<<"Usage: fast_width_sweep.exe <13byte.dat> <budget_bytes> <width_start> <width_end> <output.csv> <resume:0|1>\n";return 2;}
    const std::string path=argv[1],outpath=argv[5];
    const uint64_t budget=std::stoull(argv[2]);
    const int wstart=std::stoi(argv[3]),wend=std::stoi(argv[4]);
    const bool resume=std::stoi(argv[6])!=0;
    if(budget==0||wstart<1||wend<wstart || wend>int(std::numeric_limits<int>::max()/(4LL*HASH_ROWS)))throw std::runtime_error("invalid range/budget");
    std::unordered_map<std::string,uint32_t> counts;
    auto keys=read_keys(path,counts);const size_t total=keys.size();
    const std::vector<double> phis={0.001,0.003,0.005};
    std::vector<Truth> thresholds;
    for(double phi:phis){Truth t{phi,uint64_t(std::ceil(phi*double(total))),0};for(auto&x:counts)if(x.second>=t.cutoff)++t.hh;thresholds.push_back(t);}
    const std::string algo=HEAP_KIND==1?"CMHeap":"CountHeap";
    const std::string dataset=[&]{auto p=path.find_last_of("/\\");auto fn=path.substr(p==std::string::npos?0:p+1);auto dot=fn.find_last_of('.');return fn.substr(0,dot);}();
    std::unordered_set<std::string> done;
    if(resume){std::ifstream old(outpath);std::string line;std::getline(old,line);while(std::getline(old,line)){auto comma=line.find(',');if(comma==std::string::npos)continue; auto fields=std::vector<std::string>();std::string item;std::istringstream ss(line);while(std::getline(ss,item,','))fields.push_back(item);if(fields.size()>7 && fields[0]==algo)done.insert(fields[7]);}}
    std::ofstream out(outpath,resume?std::ios::app:std::ios::trunc);
    if(!out)throw std::runtime_error("cannot create output csv");
    if(!resume||out.tellp()==0)write_header(out);
    out<<std::setprecision(12);
    std::cout<<"loaded="<<total<<" true_hh="<<thresholds[0].hh<<','<<thresholds[1].hh<<','<<thresholds[2].hh<<" widths="<<wstart<<".."<<wend<<"\n"<<std::flush;
    int done_count=0,skip_count=0;const auto scan_start=Clock::now();
    for(int w=wstart;w<=wend;w++){
        if(done.count(std::to_string(w))){++skip_count;continue;}
        const int bytes=int(4LL*HASH_ROWS*w);
        S sketch(bytes);
        const uint64_t initial=mem(sketch);
        if(initial>budget)continue; // illegal parameter under budget; no accuracy filtering.
        const auto ti=Clock::now();
        for(auto& key:keys) sketch.insert(key.data());
        const auto te=Clock::now();
        const uint64_t memory=mem(sketch);
        if(memory>budget){std::cerr<<"WARNING over_budget after insertion w="<<w<<" mem="<<memory<<"\n";continue;}
        const double secs=std::chrono::duration<double>(te-ti).count();
        const double mpps=secs>0?double(total)/secs/1e6:0;
        for(auto&t:thresholds){
            std::vector<std::pair<std::string,uint32_t>> answers;
            const auto tq0=Clock::now();sketch.get_heavy_hitters(static_cast<uint32_t>(t.cutoff),answers);const auto tq1=Clock::now();
            std::unordered_map<std::string,uint32_t> predicted;
            for(auto&a:answers)predicted[a.first]=a.second;
            size_t correct=0;double ae=0,re=0;
            for(auto&a:predicted){auto it=counts.find(a.first);if(it!=counts.end() && it->second>=t.cutoff){++correct;double e=std::abs(double(a.second)-it->second);ae+=e;re+=e/it->second;}}
            double p=predicted.empty()?(t.hh==0?1:0):double(correct)/predicted.size();
            double r=t.hh==0?1:double(correct)/t.hh;
            double f1=p+r?2*p*r/(p+r):0;
            double qms=std::chrono::duration<double,std::milli>(tq1-tq0).count();
            write_row(out,algo,dataset,t,budget,w,memory,total,predicted.size(),correct,p,r,f1,correct?ae/correct:0,correct?re/correct:0,mpps,qms,"ok","");
        }
        out.flush();++done_count;
        if(done_count<=3 || done_count%100==0 || w==wend){double elapsed=std::chrono::duration<double>(Clock::now()-scan_start).count();double rate=done_count/ std::max(1e-9,elapsed);double eta=(wend-w)/std::max(rate,1e-9);std::cout<<"w="<<w<<" done="<<done_count<<" skipped_existing="<<skip_count<<" mem="<<memory<<" ETA_est="<<int(eta)<<"s\n"<<std::flush;}
    }
    std::cout<<"finished="<<done_count<<" skipped_existing="<<skip_count<<" CSV="<<outpath<<"\n";
    return 0;
  }catch(const std::exception&e){std::cerr<<"error="<<e.what()<<'\n';return 1;}
}
