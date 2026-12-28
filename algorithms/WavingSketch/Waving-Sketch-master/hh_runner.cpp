
#include <iostream>
#include <fstream>
#include <vector>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <iomanip>
#include <stdexcept>

#include "include/Waving.h"

// 使用原版 WavingSketch 核心算法
using Sketch = WavingSketch<8, 1, 4>;

int main(int argc, char* argv[]) {
    if (argc != 4) {
        std::cerr
            << "Usage: hh_runner.exe <data_path> "
            << "<threshold> <bucket_num>\n";
        return 1;
    }

    try {
        const char* data_path = argv[1];
        uint32_t threshold =
            static_cast<uint32_t>(std::stoul(argv[2]));
        uint32_t bucket_num =
            static_cast<uint32_t>(std::stoul(argv[3]));

        if (threshold == 0 || bucket_num == 0) {
            std::cerr << "Invalid threshold or bucket_num\n";
            return 1;
        }

        std::ifstream input(data_path, std::ios::binary);

        if (!input) {
            std::cerr << "Cannot open dataset\n";
            return 1;
        }

        Sketch sketch(bucket_num);

        const size_t memory_bytes =
            sketch.GetMemoryBytes();

        char record[13];
        uint64_t total_records = 0;

        using Clock = std::chrono::steady_clock;

        
        // 先读取完整数据集，文件读取不计入插入耗时
        std::vector<Data<4>> keys;

        while (input.read(record, sizeof(record))) {
            Data<4> key;
            std::memcpy(key.str, record, 4);
            keys.push_back(key);
        }

        if (input.gcount() != 0 || input.bad()) {
            std::cerr << "Invalid or incomplete dataset\n";
            return 1;
        }

        total_records = keys.size();

        // 仅测量 Sketch 插入操作
        auto insert_start = Clock::now();

        for (const auto& key : keys) {
            sketch.Init(key);
        }

        auto insert_end = Clock::now();


        double insert_seconds =
            std::chrono::duration<double>(
                insert_end - insert_start
            ).count();

        double insert_mpps = 0.0;

        if (insert_seconds > 0) {
            insert_mpps =
                total_records / insert_seconds / 1e6;
        }

        // 统计 HH 候选导出时间
        
        constexpr int QUERY_REPEATS = 1000;

        std::vector<std::pair<Data<4>, int>> candidates;
        volatile size_t query_sink = 0;

        auto query_start = Clock::now();

        for (int r = 0; r < QUERY_REPEATS; ++r) {
            candidates =
                sketch.GetCandidates(static_cast<int>(threshold));

            // 确保重复查询的结果被使用
            query_sink += candidates.size();
        }

        auto query_end = Clock::now();


        double query_ms =
    std::chrono::duration<double, std::milli>(
        query_end - query_start
    ).count() / QUERY_REPEATS;

        // stdout 只输出 HH 候选，便于 Python 解析
        for (const auto& candidate : candidates) {
            const Data<4>& key = candidate.first;

            // 按小端序转换为 uint32_t
            uint32_t id =
                static_cast<uint32_t>(key.str[0]) |
                (static_cast<uint32_t>(key.str[1]) << 8) |
                (static_cast<uint32_t>(key.str[2]) << 16) |
                (static_cast<uint32_t>(key.str[3]) << 24);

            std::cout << id << " "
                      << candidate.second << "\n";
        }

        // stderr 输出性能与配置指标
        std::cerr << "BUCKET_NUM=" << bucket_num << "\n";

std::cerr << "BUCKET_BYTES="
          << Sketch::GetBucketBytes() << "\n";

std::cerr << "MEMORY_BYTES=" << memory_bytes << "\n";
        std::cerr << "TOTAL_RECORDS=" << total_records << "\n";
        std::cerr << std::fixed << std::setprecision(6);
        std::cerr << "INSERT_MPPS=" << insert_mpps << "\n";
        std::cerr << "HH_QUERY_MS=" << query_ms << "\n";

        return 0;
    }
    catch (const std::exception& e) {
        std::cerr << "ERROR=" << e.what() << "\n";
        return 1;
    }
}
