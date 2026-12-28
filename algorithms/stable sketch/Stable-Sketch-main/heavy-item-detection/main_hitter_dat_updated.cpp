// Standalone 13-byte DAT heavy-hitter test runner for the author's Stable-Sketch.
// Usage: ./main_hitter_dat input.dat phi memory_kib [depth] [seed] [width]
#include "StableSketch.hpp"
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>
#include <chrono>

static uint32_t id_of(const unsigned char* bytes) {
    uint32_t id = 0;
    std::memcpy(&id, bytes, 4);  // Treat raw first 4 bytes as the identifier.
    return id;
}

int main(int argc, char** argv) {
    if (argc < 4 || argc > 7) {
        std::cerr << "Usage: " << argv[0] << " <13-byte-dat> <phi> <memory_kib> [depth=4] [seed=13] [width=auto]\n";
        return 2;
    }
    try {
        const std::string path = argv[1];
        const double phi = std::stod(argv[2]);
        const int kib = std::stoi(argv[3]);
        const int depth = argc >= 5 ? std::stoi(argv[4]) : 4;
        const unsigned seed = argc >= 6 ? static_cast<unsigned>(std::stoul(argv[5])) : 13;
        if (!(phi > 0.0 && phi < 1.0) || kib <= 0 || depth <= 0)
            throw std::runtime_error("phi, memory_kib, or depth out of range");
        std::ifstream input(path, std::ios::binary | std::ios::ate);
        if (!input) throw std::runtime_error("Cannot open input file: " + path);
        const std::streamoff filesize = input.tellg();
        if (filesize <= 0 || filesize % 13 != 0)
            throw std::runtime_error("Input must contain a positive whole number of 13-byte records");
        const uint64_t n_expected = static_cast<uint64_t>(filesize / 13);
        input.seekg(0);
        std::unordered_map<uint32_t, uint64_t> ground;
        // Keep keys in RAM: I/O and ground-truth generation are outside insertion timing.
        std::vector<uint32_t> keys;
        keys.reserve(n_expected);
        std::array<unsigned char, 13> record{};
        uint64_t n = 0;
        while (input.read(reinterpret_cast<char*>(record.data()), 13)) {
            const uint32_t id = id_of(record.data());
            ++ground[id];
            keys.push_back(id);
            ++n;
        }
        if (n != n_expected) throw std::runtime_error("Read count does not match file size");
        const double hh_boundary = phi * static_cast<double>(n);
        uint64_t true_hh = 0;
        for (const auto& p : ground) if (static_cast<double>(p.second) > hh_boundary) ++true_hh;
        // In streams without HH, retain the record and mark accuracy as undefined.

        // StableSketch allocates each bucket separately: 8-byte key, two 4-byte counters,
        // and one pointer per bucket; plus 3 hash-seed arrays and object bookkeeping.
        // This is a requested-memory approximation, NOT measured malloc/RSS usage.
        constexpr uint64_t bytes_per_bucket_data = 16;
        constexpr uint64_t bytes_per_bucket_pointer = sizeof(void*);
        const uint64_t bytes_per_bucket = bytes_per_bucket_data + bytes_per_bucket_pointer;
        const uint64_t requested = static_cast<uint64_t>(kib) * 1024;
        const uint64_t fixed_overhead = 3ULL * depth * sizeof(unsigned long) + sizeof(StableSketch);
        if (requested <= fixed_overhead) throw std::runtime_error("memory budget too small");
        const uint64_t total_buckets = (requested - fixed_overhead) / bytes_per_bucket;
        const uint64_t auto_width = total_buckets / static_cast<uint64_t>(depth);
        const uint64_t width = argc >= 7 ? std::stoull(argv[6]) : auto_width;
        if (width == 0 || width > static_cast<uint64_t>(std::numeric_limits<int>::max()))
            throw std::runtime_error("memory budget too small or too large for depth");
        const uint64_t estimated_allocated = width * depth * bytes_per_bucket +
                                             3ULL * depth * sizeof(unsigned long) +
                                             sizeof(StableSketch);
        if (estimated_allocated > requested)
            throw std::runtime_error("Depth and Width exceed memory budget");

        std::srand(seed);
        StableSketch sketch(depth, static_cast<int>(width), 8 * LGN);
        const auto before = std::chrono::steady_clock::now();
        for (uint32_t id : keys) {
            std::array<unsigned char, LGN> key{};
            std::memcpy(key.data(), &id, 4);
            sketch.Update(key.data(), 1);
        }
        const auto after = std::chrono::steady_clock::now();
        myvector result;
        const auto q0 = std::chrono::steady_clock::now();
        sketch.Query(static_cast<val_tp>(std::floor(hh_boundary)), result);
        const auto q1 = std::chrono::steady_clock::now();
        // De-duplicate reported identifiers, with maximum estimated frequency.
        std::unordered_map<uint32_t, uint64_t> predicted;
        for (const auto& item : result) {
            const uint32_t id = id_of(item.first.key);
            auto it = predicted.find(id);
            if (it == predicted.end()) predicted.emplace(id, item.second);
            else if (it->second < item.second) it->second = item.second;
        }
        uint64_t tp = 0;
        double relative_error_sum = 0.0;
        double absolute_error_sum = 0.0;
        for (const auto& p : predicted) {
            const auto it = ground.find(p.first);
            if (it != ground.end() && static_cast<double>(it->second) > hh_boundary) {
                ++tp;
                const double ae = std::abs(static_cast<double>(p.second) - static_cast<double>(it->second));
                absolute_error_sum += ae;
                relative_error_sum += ae / it->second;
            }
        }
        const uint64_t predicted_hh = predicted.size();
        const double nan = std::numeric_limits<double>::quiet_NaN();
        const double precision = true_hh ? (predicted_hh ? double(tp) / predicted_hh : 0.0) : nan;
        const double recall = true_hh ? double(tp) / true_hh : nan;
       const double f1 =
    std::isfinite(precision) &&
    std::isfinite(recall) &&
    precision + recall > 0.0
        ? 2.0 * precision * recall / (precision + recall)
        : (true_hh > 0 ? 0.0 : nan);
        const double aae = tp ? absolute_error_sum / tp : nan;
        const double are = tp ? relative_error_sum / tp : nan;
        const double sec = std::chrono::duration<double>(after-before).count();
        const double qms = std::chrono::duration<double,std::milli>(q1-q0).count();
        std::cout << std::fixed << std::setprecision(6);
        std::cout << "dataset=" << path << "\n"
                  << "phi=" << phi << "\n"
                  << "memory_budget_kib=" << kib << "\n"
                  << "depth=" << depth << "\n"
                  << "width=" << width << "\n"
                  << "seed=" << seed << "\n"
                  << "total_records=" << n << "\n"
                  << "distinct_keys=" << ground.size() << "\n"
                  << "true_hh=" << true_hh << "\n"
                  << "predicted_hh=" << predicted_hh << "\n"
                  << "correct_hh=" << tp << "\n"
                  << "precision=" << precision << "\n"
                  << "recall=" << recall << "\n"
                  << "f1=" << f1 << "\n"
                  << "aae=" << aae << "\n"
                  << "are=" << are << "\n"
                  << "insert_mpps=" << (sec > 0 ? n / sec / 1e6 : 0) << "\n"
                  << "hh_query_ms=" << qms << "\n"
                  << "estimated_requested_memory_bytes=" << estimated_allocated << "\n"
                  << "memory_bytes=" << estimated_allocated << "\n"
                  << "metrics_status=" << (true_hh == 0 ? "no_true_hh" : "ok") << "\n"
                  << "meets_precision_recall_095=" << (std::isfinite(precision) && std::isfinite(recall) && precision >= 0.95 && recall >= 0.95 ? "yes" : "no") << "\n";
    } catch (const std::exception& ex) {
        std::cerr << "Error: " << ex.what() << '\n';
        return 1;
    }
}
