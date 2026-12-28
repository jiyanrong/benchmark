// Parameter-grid runner: one DAT read, independent fresh sketch per (k,d,w), three phi per insertion.
// Does NOT claim exhaustive integer enumeration. Does NOT filter by accuracy.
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
#if HEAP_KIND == 1
#include "../CMHeap/CMHeap.h"
template<int K,int D> using Sketch=CMHeap<4,K,D>;
#else
#include "../CountHeap/CountHeap.h"
template<int K,int D> using Sketch=CountHeap<4,K,D>;
#endif
using Clock=std::chrono::steady_clock;
using Key=std::array<uint8_t,4>;
static constexpr uint64_t MAX_BUDGET=64ULL*1024;
static const std::vector<int> WIDTHS={32,64,96,128,192,256,384,512,768,1024,1536,2048,3072,4096};
static const std::vector<double> PHIS={0.001,0.003,0.005};
static const char* ALGO=HEAP_KIND==1?"CMHeap":"CountHeap";
struct Truth{double phi;uint64_t cutoff;size_t hh;};
struct Env{
    const std::vector<Key>& keys;
    const std::unordered_map<std::string,uint32_t>& counts;
    const std::vector<Truth>& truth;
    std::string dataset;
    std::ostream& out;
    std::unordered_set<std::string>& completed;
    uint64_t finished=0,skipped=0,invalid=0,eligible=0;
    Clock::time_point start=Clock::now();
};
static std::vector<Key> read_keys(const std::string& path,std::unordered_map<std::string,uint32_t>& counts){
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    if(!in)throw std::runtime_error("cannot open DAT");
    const auto nbytes=in.tellg();
    if(nbytes<=0 || nbytes%13!=0)throw std::runtime_error("DAT length is not a positive multiple of 13");
    size_t n=static_cast<size_t>(nbytes/13);
    std::vector<Key> keys;keys.reserve(n);counts.reserve(n/8+1);
    in.seekg(0);char record[13];
    for(size_t i=0;i<n;i++){
        if(!in.read(record,13))throw std::runtime_error("truncated DAT");
        Key a{};std::memcpy(a.data(),record,4);keys.push_back(a);
        ++counts[std::string(record,4)];
    }
    return keys;
}
template<typename S,int D>static uint64_t logical_memory(const S& s){
    uint64_t m=sizeof(s)+uint64_t(D)*uint64_t(s.w)*sizeof(int);
#if HEAP_KIND == 1
    m+=uint64_t(D+2)*sizeof(BOBHash32);
#else
    m+=uint64_t(2*D)*sizeof(BOBHash32);
    m+=uint64_t(s.ht.bucket_count())*sizeof(void*);
    m+=uint64_t(s.ht.size())*(sizeof(typename decltype(s.ht)::value_type)+sizeof(void*));
#endif
    return m;
}
static std::string cfg(int k,int d,int w){return std::to_string(k)+":"+std::to_string(d)+":"+std::to_string(w);}
static void header(std::ostream& out){out<<"algorithm,dataset,phi,memory_budget_kb,seed,heap_capacity,depth,width,cm_requested_bytes,memory_bytes,total_records,threshold,true_hh,predicted_hh,correct_hh,precision,recall,f1,aae,are,insert_mpps,hh_query_ms,status,error,eligible_16kb,eligible_32kb,eligible_64kb\n";}
template<int K,int D>static void run_widths(Env& e){
    for(int w:WIDTHS){
        const auto id=cfg(K,D,w);
        if(e.completed.count(id)){++e.skipped;continue;}
        const uint64_t requested=uint64_t(D)*uint64_t(w)*sizeof(int);
        if(requested>MAX_BUDGET){++e.invalid;continue;}
        Sketch<K,D> sketch(static_cast<int>(requested));
        const auto initial=logical_memory<Sketch<K,D>,D>(sketch);
        if(initial>MAX_BUDGET){++e.invalid;continue;}
        const auto start=Clock::now();
        try {
            for(const auto& key:e.keys)
                sketch.insert(const_cast<uint8_t*>(key.data()));
        } catch (const std::exception& ex) {
            std::cerr << "CONFIG_FAILED k=" << K
                      << " d=" << D << " w=" << w
                      << " reason=" << ex.what() << "\n" << std::flush;
            ++e.skipped;
            continue;
        }
        const auto stop=Clock::now();
        const auto memory=logical_memory<Sketch<K,D>,D>(sketch);
        if(memory>MAX_BUDGET){++e.invalid;continue;}
        const double secs=std::chrono::duration<double>(stop-start).count();
        const double mpps=secs>0?double(e.keys.size())/secs/1e6:0;
        for(const auto& t:e.truth){
            std::vector<std::pair<std::string,uint32_t>> answers;
            const auto qstart=Clock::now();sketch.get_heavy_hitters(static_cast<uint32_t>(t.cutoff),answers);const auto qstop=Clock::now();
            std::unordered_map<std::string,uint32_t> pred;
            for(const auto& item:answers)pred[item.first]=item.second;
            size_t correct=0;double ae=0,re=0;
            for(const auto& item:pred){auto it=e.counts.find(item.first);
                if(it!=e.counts.end() && it->second>=t.cutoff){++correct;
                    double err=std::abs(double(item.second)-it->second);ae+=err;re+=err/it->second;
                }
            }
            double p=pred.empty()?(t.hh==0?1:0):double(correct)/pred.size();
            double r=t.hh==0?1:double(correct)/t.hh;
            double f1=(p+r)>0?2*p*r/(p+r):0;
            double query_ms=std::chrono::duration<double,std::milli>(qstop-qstart).count();
            e.out<<ALGO<<','<<e.dataset<<','<<t.phi<<",64,13,"<<K<<','<<D<<','<<w<<','<<requested<<','<<memory<<','<<e.keys.size()<<','<<t.cutoff<<','<<t.hh<<','<<pred.size()<<','<<correct<<','<<p<<','<<r<<','<<f1<<','<<(correct?ae/correct:0)<<','<<(correct?re/correct:0)<<','<<mpps<<','<<query_ms<<",ok,,"<<(memory<=16384?1:0)<<','<<(memory<=32768?1:0)<<",1\n";
        }
        e.out.flush();++e.finished;++e.eligible;
        if(e.finished<=3 ||e.finished%20==0){double elapsed=std::chrono::duration<double>(Clock::now()-e.start).count();
            std::cout<<"finished="<<e.finished<<" k="<<K<<" d="<<D<<" w="<<w<<" memory="<<memory<<" elapsed="<<int(elapsed)<<"s\n"<<std::flush;}
    }
}
static void sweep(Env& e){
    run_widths<16,2>(e);
    run_widths<16,3>(e);
    run_widths<16,4>(e);
    run_widths<32,2>(e);
    run_widths<32,3>(e);
    run_widths<32,4>(e);
    run_widths<64,2>(e);
    run_widths<64,3>(e);
    run_widths<64,4>(e);
    run_widths<80,2>(e);
    run_widths<80,3>(e);
    run_widths<80,4>(e);
    run_widths<96,2>(e);
    run_widths<96,3>(e);
    run_widths<96,4>(e);
    run_widths<128,2>(e);
    run_widths<128,3>(e);
    run_widths<128,4>(e);
    run_widths<160,2>(e);
    run_widths<160,3>(e);
    run_widths<160,4>(e);
    run_widths<192,2>(e);
    run_widths<192,3>(e);
    run_widths<192,4>(e);
    run_widths<256,2>(e);
    run_widths<256,3>(e);
    run_widths<256,4>(e);
    run_widths<384,2>(e);
    run_widths<384,3>(e);
    run_widths<384,4>(e);
    run_widths<512,2>(e);
    run_widths<512,3>(e);
    run_widths<512,4>(e);
}

int main(int argc,char**argv){
try{
    if(argc!=4){std::cerr<<"Usage: fast_grid.exe <13-byte.dat> <output.csv> <resume:0|1>\n";return 2;}
    std::string path=argv[1],outpath=argv[2];bool resume=std::stoi(argv[3])!=0;
    std::unordered_map<std::string,uint32_t> counts;
    auto keys=read_keys(path,counts);
    std::vector<Truth> truth;
    for(double phi:PHIS){Truth t{phi,uint64_t(std::ceil(phi*double(keys.size()))),0};
        for(auto&entry:counts)if(entry.second>=t.cutoff)++t.hh;truth.push_back(t);}
    auto slash=path.find_last_of("/\\");auto basename=path.substr(slash==std::string::npos?0:slash+1);
    auto dot=basename.find_last_of('.');if(dot!=std::string::npos)basename.resize(dot);
    std::unordered_set<std::string> completed;
    if(resume){
        std::ifstream prior(outpath);std::string line;std::getline(prior,line);
        while(std::getline(prior,line)){
            std::vector<std::string> fields;std::istringstream ss(line);std::string value;
            while(std::getline(ss,value,','))fields.push_back(value);
            if(fields.size()>7 && fields[0]==ALGO && fields[1]==basename && fields[2]=="0.001")
                completed.insert(cfg(std::stoi(fields[5]),std::stoi(fields[6]),std::stoi(fields[7])));
        }
    }
    std::ofstream out(outpath,resume?std::ios::app:std::ios::trunc);
    if(!out)throw std::runtime_error("cannot write CSV");
    if(!resume || out.tellp()==0)header(out);
    out<<std::setprecision(12);
    Env env{keys,counts,truth,basename,out,completed};
    std::cout<<"algorithm="<<ALGO<<" loaded="<<keys.size()<<" true_hh="<<truth[0].hh<<','<<truth[1].hh<<','<<truth[2].hh<<" grid_pairs="<<33<<" grid_widths="<<WIDTHS.size()<<" total_candidate_grid="<<33*WIDTHS.size()<<"\n"<<std::flush;
    sweep(env);
    std::cout<<"DONE algorithm="<<ALGO<<" valid="<<env.eligible<<" skipped_existing="<<env.skipped<<" outside_64KB="<<env.invalid<<" file="<<outpath<<"\n";
    return 0;
}catch(const std::exception& e){std::cerr<<"error="<<e.what()<<'\n';return 1;}
}
