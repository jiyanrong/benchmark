// Independent CMHeap/CountHeap HH runner for 13-byte DAT records with 4-byte keys.
// Usage: hh_heap_runner <input.dat> <phi> <cm_counter_bytes> <total_budget_bytes>
// Compile with -DHEAP_KIND=1 (CMHeap) or -DHEAP_KIND=2 (CountHeap),
//             -DHEAP_CAPACITY=<K> -DHASH_ROWS=<d>.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#ifndef HEAP_KIND
#define HEAP_KIND 1
#endif
#ifndef HEAP_CAPACITY
#define HEAP_CAPACITY 16
#endif
#ifndef HASH_ROWS
#define HASH_ROWS 3
#endif
#if HEAP_KIND == 1
#include "../CMHeap/CMHeap.h"
template <int C, int D> using Sketch = CMHeap<4,C,D>;
#elif HEAP_KIND == 2
#include "../CountHeap/CountHeap.h"
template <int C, int D> using Sketch = CountHeap<4,C,D>;
#else
#error "HEAP_KIND must be 1 or 2"
#endif

static_assert(HEAP_CAPACITY >= 2 && HASH_ROWS > 0, "Positive heap size / rows required");
static uint64_t logical_bytes(const Sketch<HEAP_CAPACITY,HASH_ROWS>& s) {
    // 'sizeof' includes the heap array and CMHeap's in-object cuckoo table;
    // dynamically allocated counters/hashes must be added separately.
    uint64_t result = sizeof(s) + uint64_t(HASH_ROWS) * uint64_t(s.w) * sizeof(int);
#if HEAP_KIND == 1
    result += uint64_t(HASH_ROWS + 2) * sizeof(BOBHash32); // sketch rows + cuckoo hashes
#else
    result += uint64_t(2*HASH_ROWS) * sizeof(BOBHash32);
    // std::unordered_map allocates a bucket array and one node per current element.
    // This is a logical memory estimate; not an allocator-inclusive measurement.
    result += uint64_t(s.ht.bucket_count()) * sizeof(void*);
    result += uint64_t(s.ht.size()) * (sizeof(typename decltype(s.ht)::value_type) + sizeof(void*));
#endif
    return result;
}

int main(int argc, char** argv) {
    try {
        if (argc != 5) {
            std::cerr << "Usage: hh_heap_runner <13-byte-data.dat> <phi> <cm_counter_bytes> <total_budget_bytes>\n";
            return 2;
        }
        const double phi = std::stod(argv[2]);
        const long long cm_bytes_ll = std::stoll(argv[3]);
        const long long budget_ll = std::stoll(argv[4]);
        if (budget_ll <= 0) throw std::runtime_error("total budget must be positive");
        const uint64_t total_budget = static_cast<uint64_t>(budget_ll);
        if (!(phi > 0 && phi < 1) || cm_bytes_ll < 4LL*HASH_ROWS || cm_bytes_ll > std::numeric_limits<int>::max())
            throw std::runtime_error("invalid phi or counter-array bytes");
        const int cm_bytes = static_cast<int>(cm_bytes_ll);
        auto s = std::make_unique<Sketch<HEAP_CAPACITY,HASH_ROWS>>(cm_bytes);
        if (s->w <= 0) throw std::runtime_error("width is zero");
        const uint64_t initial_memory = logical_bytes(*s);
        if (initial_memory > total_budget)
            throw std::runtime_error("initial sketch logical memory exceeds total budget: " + std::to_string(initial_memory) + " > " + std::to_string(total_budget));

        std::ifstream in(argv[1], std::ios::binary | std::ios::ate);
        if (!in) throw std::runtime_error("cannot open input data");
        const std::streamoff size = in.tellg();
        if (size <= 0 || size % 13 != 0) throw std::runtime_error("DAT size must be a nonzero multiple of 13");
        const uint64_t total = static_cast<uint64_t>(size / 13);
        const uint64_t cutoff = static_cast<uint64_t>(std::ceil(phi * double(total)));
        in.seekg(0);

        std::unordered_map<std::string, uint32_t> truth;
        std::vector<std::string> keys;
        keys.reserve(static_cast<size_t>(total));
        char record[13];
        while (in.read(record, sizeof(record))) {
            std::string key(record, 4);
            ++truth[key];
            keys.emplace_back(std::move(key));
        }
        if (keys.size() != total) throw std::runtime_error("incomplete data read");
        const auto ti = std::chrono::steady_clock::now();
        for (auto& k : keys) s->insert(reinterpret_cast<uint8_t*>(&k[0]));
        const auto te = std::chrono::steady_clock::now();
        std::vector<std::pair<std::string, uint32_t>> answers;
        const auto tq0 = std::chrono::steady_clock::now();
        s->get_heavy_hitters(static_cast<uint32_t>(cutoff), answers);
        const auto tq1 = std::chrono::steady_clock::now();
        size_t real_hh=0;
        for (auto& p:truth) real_hh += p.second >= cutoff;
        std::unordered_map<std::string, uint32_t> predicted;
        for (auto& p:answers) predicted[p.first]=p.second;
        size_t correct=0;
        double abs_sum=0, rel_sum=0;
        for (auto& p:predicted) {
            auto it=truth.find(p.first);
            if (it!=truth.end() && it->second>=cutoff) {
                ++correct;
                double e=std::abs(double(p.second)-double(it->second));
                abs_sum+=e;
                rel_sum+=e/double(it->second);
            }
        }
        const double precision=predicted.empty()? (real_hh==0?1.0:0.0):double(correct)/predicted.size();
        const double recall=real_hh==0?1.0:double(correct)/real_hh;
        const double f1=precision+recall==0?0:2*precision*recall/(precision+recall);
        const double seconds=std::chrono::duration<double>(te-ti).count();
        const double qms=std::chrono::duration<double,std::milli>(tq1-tq0).count();
        const uint64_t memory=logical_bytes(*s);
        if (memory > total_budget)
            throw std::runtime_error("final sketch logical memory exceeds total budget: " + std::to_string(memory) + " > " + std::to_string(total_budget));
        std::cout << std::setprecision(12)
          << "algorithm=" << (HEAP_KIND==1?"CMHeap":"CountHeap") << '\n'
          << "memory_bytes=" << memory << '\n'
          << "memory_budget_bytes=" << total_budget << '\n'
          << "memory_budget_ok=yes" << '\n'
          << "memory_model=logical_object_arrays_hashes_and_index_estimate" << '\n'
          << "heap_capacity=" << HEAP_CAPACITY << '\n'
          << "depth=" << HASH_ROWS << '\n'
          << "width=" << s->w << '\n'
          << "cm_requested_bytes=" << cm_bytes << '\n'
          << "total_records=" << total << '\n'
          << "threshold=" << cutoff << '\n'
          << "true_hh=" << real_hh << '\n'
          << "predicted_hh=" << predicted.size() << '\n'
          << "correct_hh=" << correct << '\n'
          << "precision=" << precision << '\n'
          << "recall=" << recall << '\n'
          << "f1=" << f1 << '\n'
          << "aae=" << (correct?abs_sum/correct:0) << '\n'
          << "are=" << (correct?rel_sum/correct:0) << '\n'
          << "insert_mpps=" << (seconds>0? double(total)/seconds/1e6:0) << '\n'
          << "hh_query_ms=" << qms << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "error=" << e.what() << '\n';
        return 1;
    }
}
