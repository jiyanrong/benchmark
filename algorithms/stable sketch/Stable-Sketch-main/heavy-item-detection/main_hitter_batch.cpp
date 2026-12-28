// Stable-Sketch batch HH runner: load 13-byte DAT once, update once per (d,w,seed), query for each phi.
// Usage: ./main_hitter_batch DATASET.dat JOBS.tsv PHIS_CSV SEED
// JOBS.tsv: one line per requested configuration: depth<TAB>width<TAB>phi-mask
// phi-mask bit i = 1 means compute PHIS_CSV[i].
// Emits tab-separated RESULT lines; one per (d,w,phi), with 12 metric columns.
#include "StableSketch.hpp"
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

static uint32_t get_id(const unsigned char* p) {
    uint32_t out = 0;
    std::memcpy(&out, p, 4);
    return out;
}

static std::vector<double> parse_phis(const std::string& s) {
    std::vector<double> phis;
    std::istringstream in(s);
    std::string t;
    while (std::getline(in, t, ',')) {
        double p = std::stod(t);
        if (!std::isfinite(p) || p <= 0 || p >= 1) throw std::runtime_error("phi must be between 0 and 1");
        phis.push_back(p);
    }
    if (phis.empty() || phis.size() > 20) throw std::runtime_error("invalid number of thresholds");
    return phis;
}

int main(int argc, char** argv) {
    if (argc != 5) {
        std::cerr << "Usage: " << argv[0] << " DATASET.dat JOBS.tsv PHIS_CSV SEED\n";
        return 2;
    }
    try {
        const std::string path = argv[1];
        const std::string job_path = argv[2];
        const auto phis = parse_phis(argv[3]);
        const unsigned seed = static_cast<unsigned>(std::stoul(argv[4]));
        std::ifstream input(path, std::ios::binary | std::ios::ate);
        if (!input) throw std::runtime_error("cannot open dataset: " + path);
        const std::streamoff sz = input.tellg();
        if (sz <= 0 || sz % 13 != 0) throw std::runtime_error("invalid 13-byte record size");
        const auto n = static_cast<uint64_t>(sz / 13);
        if (n > static_cast<uint64_t>(std::numeric_limits<size_t>::max())) throw std::runtime_error("dataset too large");
        input.seekg(0);
        std::vector<uint64_t> keys;
        keys.reserve(static_cast<size_t>(n));
        std::unordered_map<uint32_t,uint64_t> ground;
        std::array<unsigned char,13> record{};
        for (uint64_t i=0; i<n; ++i) {
            if (!input.read(reinterpret_cast<char*>(record.data()), 13)) throw std::runtime_error("short read");
            const uint32_t id = get_id(record.data());
            // Eight-byte zero-padded representation matches main_hitter_dat_updated.cpp.
            keys.push_back(static_cast<uint64_t>(id));
            ++ground[id];
        }
        input.close();

        std::vector<uint64_t> true_hh(phis.size(), 0);
        std::vector<double> boundaries;
        boundaries.reserve(phis.size());
        for (size_t i=0; i<phis.size(); ++i) {
            const double boundary = phis[i] * static_cast<double>(n);
            boundaries.push_back(boundary);
            for (const auto& item : ground) if (static_cast<double>(item.second) > boundary) ++true_hh[i];
        }
        std::ifstream jobs(job_path);
        if (!jobs) throw std::runtime_error("cannot open job list: " + job_path);
        std::cout << std::fixed << std::setprecision(6);
        std::string line;
        size_t config_count=0;
        while (std::getline(jobs, line)) {
            if (line.empty()) continue;
            std::istringstream row(line);
            int depth=0,width=0;
            unsigned mask=0;
            if (!(row >> depth >> width >> mask) || depth <= 0 || width <= 0 || !mask)
                throw std::runtime_error("bad job line: " + line);
            const uint64_t memory_bytes = 56ULL + 24ULL * depth + 24ULL * depth * width;
            std::srand(seed); // same deterministic randomness as standalone for EACH configuration
            StableSketch sketch(depth,width,8*LGN);
            const auto t0 = std::chrono::steady_clock::now();
            for (uint64_t key : keys) sketch.Update(reinterpret_cast<unsigned char*>(&key),1);
            const auto t1 = std::chrono::steady_clock::now();
            const double insert_sec = std::chrono::duration<double>(t1-t0).count();
            const double insert_mpps = insert_sec > 0 ? n / insert_sec / 1e6 : 0.;
            for (size_t i=0; i<phis.size(); ++i) {
                if (!(mask & (1u << i))) continue;
                myvector results;
                const auto q0 = std::chrono::steady_clock::now();
                // Original StableSketch::Query logs "results.size"; suppress logging without altering author's source.
                const auto old_state = std::cout.rdstate();
                std::cout.setstate(std::ios::failbit);
                sketch.Query(static_cast<val_tp>(std::floor(boundaries[i])), results);
                std::cout.clear(old_state);
                const auto q1 = std::chrono::steady_clock::now();
                const double query_ms=std::chrono::duration<double,std::milli>(q1-q0).count();
                std::unordered_map<uint32_t,uint64_t> predicted;
                for (const auto& item : results) {
                    const uint32_t id = get_id(item.first.key);
                    auto it=predicted.find(id);
                    if (it == predicted.end()) predicted.emplace(id,item.second);
                    else if (it->second < item.second) it->second=item.second;
                }
                uint64_t tp=0;
                double abs_sum=0,rel_sum=0;
                for (const auto& p: predicted) {
                    const auto it=ground.find(p.first);
                    if (it!=ground.end() && static_cast<double>(it->second)>boundaries[i]) {
                        ++tp;
                        const double ae=std::abs(static_cast<double>(p.second)-static_cast<double>(it->second));
                        abs_sum+=ae;
                        rel_sum+=ae/static_cast<double>(it->second);
                    }
                }
                const double nan=std::numeric_limits<double>::quiet_NaN();
                const uint64_t pred_count=predicted.size();
                const double precision=true_hh[i] ? (pred_count ? static_cast<double>(tp)/pred_count : 0.) : nan;
                const double recall=true_hh[i] ? static_cast<double>(tp)/true_hh[i] : nan;
                const double f1=std::isfinite(precision) && std::isfinite(recall) ?
                    (precision+recall>0 ? 2*precision*recall/(precision+recall) : 0.) : nan;
                const double aae=tp ? abs_sum/tp : nan;
                const double are=tp ? rel_sum/tp : nan;
                // order: depth,width,phi, memory_bytes,total_records,true_hh,predicted_hh,correct_hh,
                // precision,recall,f1,aae,are,insert_mpps,hh_query_ms,metrics_status
                std::cout << "RESULT\t" << depth << '\t' << width << '\t' << phis[i]
                          << '\t' << memory_bytes << '\t' << n << '\t' << true_hh[i]
                          << '\t' << pred_count << '\t' << tp << '\t' << precision << '\t'
                          << recall << '\t' << f1 << '\t' << aae << '\t' << are << '\t'
                          << insert_mpps << '\t' << query_ms << '\t'
                          << (true_hh[i] == 0 ? "no_true_hh" : "ok") << '\n' << std::flush;
            }
            ++config_count;
        }
        std::cerr << "Batch completed: " << config_count << " configurations (dataset read once)\n";
    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << '\n';
        return 1;
    }
    return 0;
}
