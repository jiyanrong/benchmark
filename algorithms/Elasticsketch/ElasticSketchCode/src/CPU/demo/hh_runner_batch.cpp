#include <algorithm>
#include <chrono>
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
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "../elastic/RuntimeElasticSketch.h"

using std::string;
using Clock = std::chrono::steady_clock;

struct Record { char key[13]; };
struct Task { int buckets; int light_bytes; int phi_mask; };

static const int PHI_COUNT = 4;
static const double PHIS[PHI_COUNT] = {
    0.0001, 0.0002, 0.0005, 0.001
};
static const int LEGACY_OVERHEAD_BYTES = 1092;
static const int MAX_MEMORY_BYTES = 64 * 1024;

static std::vector<Record> read_trace(const string &path,
                                     std::unordered_map<string, int> &truth) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("Cannot open dataset: " + path);
    std::vector<Record> records;
    Record record{};
    while (in.read(record.key, sizeof(record.key))) {
        records.push_back(record);
        ++truth[string(record.key, 4)];
    }
    if (!in.eof()) throw std::runtime_error("Error reading dataset: " + path);
    if (records.empty()) throw std::runtime_error("Dataset is empty");
    return records;
}

static std::vector<Task> read_tasks(const string &path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("Cannot open task file: " + path);
    std::vector<Task> tasks;
    string line;
    size_t line_no = 0;
    while (std::getline(in, line)) {
        ++line_no;
        if (line.empty() || line[0] == '#') continue;
        if (line.rfind("bucket_num", 0) == 0) continue;
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream is(line);
        Task t{};
        if (!(is >> t.buckets >> t.light_bytes >> t.phi_mask))
            throw std::runtime_error("Bad task line " + std::to_string(line_no));
        if (t.buckets <= 0 || t.light_bytes < 64 || t.light_bytes % 64 != 0 ||
    t.phi_mask < 1 || t.phi_mask > 15 ||
    64LL * t.buckets + t.light_bytes + LEGACY_OVERHEAD_BYTES - 4 > MAX_MEMORY_BYTES)
{
    throw std::runtime_error("Illegal task at line " + std::to_string(line_no));
}
        tasks.push_back(t);
    }
    return tasks;
}

static bool has_header(const string &path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    return in && in.tellg() > 0;
}

int main(int argc, char **argv) {
    // Usage: hh_runner_batch.exe <dataset.dat> <tasks.csv> <output.csv> [query_repeats]
    if (argc < 4 || argc > 5) {
        std::cerr << "Usage: hh_runner_batch.exe <dataset.dat> <tasks.csv> <output.csv> [query_repeats]\n";
        return 1;
    }
    try {
        int repeats = argc == 5 ? std::stoi(argv[4]) : 1;
        if (repeats < 1) throw std::invalid_argument("query_repeats must >= 1");
        const auto tasks = read_tasks(argv[2]);
        if (tasks.empty()) { std::cerr << "No new tasks.\n"; return 0; }
        std::unordered_map<string, int> truth;
        auto trace = read_trace(argv[1], truth);
        std::cerr << "Loaded records=" << trace.size() << " distinct=" << truth.size()
                  << " new_configs=" << tasks.size() << "\n";

        std::unordered_set<string> true_hh[PHI_COUNT];
        for (int j = 0; j < PHI_COUNT; ++j) {
            const double boundary = static_cast<double>(trace.size()) * PHIS[j];
for (const auto &kv : truth) {
    if (static_cast<double>(kv.second) > boundary) {
        true_hh[j].insert(kv.first);
    }
}
                }

        const string output_path = argv[3];
        const bool existing = has_header(output_path);
        std::ofstream out(output_path, std::ios::app);
        if (!out) throw std::runtime_error("Cannot write CSV: " + output_path);
        if (!existing) {
            out << "bucket_num,light_bytes,memory_budget_kb,object_bytes,precision,recall,f1,aae,are,insert_mpps,hh_query_ms,phi\n";
            out.flush();
        }
        out << std::setprecision(15);

// 记录本次任务涉及哪些 phi
bool active_phi[PHI_COUNT] = {};
bool found95[PHI_COUNT] = {};

for (const auto &task : tasks) {
    for (int j = 0; j < PHI_COUNT; ++j) {
        if (task.phi_mask & (1 << j)) {
            active_phi[j] = true;
        }
    }
}

for (size_t n = 0; n < tasks.size(); ++n) {
            const Task &t = tasks[n];
            bool needed = false;

for (int j = 0; j < PHI_COUNT; ++j) {
    if ((t.phi_mask & (1 << j)) && !found95[j]) {
        needed = true;
        break;
    }
}

if (!needed) {
    continue;
}
            RuntimeElasticSketch sketch(t.buckets, t.light_bytes);
            auto start = Clock::now();
            for (auto &record : trace)
                sketch.insert(reinterpret_cast<uint8_t*>(record.key));
            double seconds = std::chrono::duration<double>(Clock::now() - start).count();
            double insert_mpps = seconds > 0 ? trace.size() / seconds / 1e6 : 0.0;
            const int object_bytes = 64 * t.buckets + t.light_bytes +
                                      LEGACY_OVERHEAD_BYTES - 4;

            for (int j = 0; j < PHI_COUNT; ++j) {
                if ((t.phi_mask & (1 << j)) == 0 || found95[j]) continue;
                const int threshold = static_cast<int>(
    std::floor(static_cast<double>(trace.size()) * PHIS[j])
);
                std::vector<std::pair<string, int>> candidates;
                const auto query_start = Clock::now();
                for (int r = 0; r < repeats; ++r) {
                    std::vector<std::pair<string, int>> temporary;
                    sketch.get_heavy_hitters(threshold, temporary);
                    if (r == repeats - 1) candidates.swap(temporary);
                }
                double query_ms = std::chrono::duration<double, std::milli>(
                    Clock::now() - query_start).count() / repeats;
                std::unordered_map<string, int> estimated;
                for (const auto &item : candidates) estimated[item.first] = item.second;
                int correct = 0;
                double abs_error = 0.0, rel_error = 0.0;
                for (const auto &kv : estimated) {
                    if (!true_hh[j].count(kv.first)) continue;
                    ++correct;
                    const int real = truth.at(kv.first);
                    const double err = std::abs(static_cast<double>(kv.second) - real);
                    abs_error += err;
                    rel_error += err / real;
                }
                const double precision = estimated.empty() ? 0.0 :
                    static_cast<double>(correct) / estimated.size();
                const double recall = true_hh[j].empty() ? 0.0 :
                    static_cast<double>(correct) / true_hh[j].size();
                const double f1 = precision + recall > 0 ?
                    2 * precision * recall / (precision + recall) : 0.0;
                if (precision >= 0.95 && recall >= 0.95) {
    found95[j] = true;
}
                out << t.buckets << ',' << t.light_bytes << ",64," << object_bytes
                    << ',' << precision << ',' << recall << ',' << f1 << ',';
                if (correct) out << abs_error / correct << ',' << rel_error / correct;
                else out << ',';
                out << ',' << insert_mpps << ',' << query_ms << ','
                    << std::fixed << std::setprecision(6) << PHIS[j]
                    << std::defaultfloat << std::setprecision(15) << '\n';
            }
            out.flush(); // A completed configuration is durable for resume.
            bool all_found = true;

for (int j = 0; j < PHI_COUNT; ++j) {
    if (active_phi[j] && !found95[j]) {
        all_found = false;
        break;
    }
}

if (all_found) {
    std::cerr << "[EARLY_STOP] All active phi reached 0.95\n";
    break;
}
            if (n < 3 || (n + 1) % 100 == 0)
                std::cerr << "[PROGRESS] " << (n + 1) << '/' << tasks.size()
                          << " bucket=" << t.buckets << " light=" << t.light_bytes << "\n";
        }
        std::cerr << "[FINISHED] configs=" << tasks.size() << "\n";
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "[ERROR] " << e.what() << '\n';
        return 2;
    }
}
