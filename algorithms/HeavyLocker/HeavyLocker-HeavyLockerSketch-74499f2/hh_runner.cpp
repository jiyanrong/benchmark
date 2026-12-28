
#include <iostream>
#include <fstream>
#include <vector>
#include <string>
#include <unordered_map>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <climits>
#include <iomanip>
#include <stdexcept>
#include <utility>

using namespace std;

#include "params.h"
#include "BOBHASH64.h"

// 原版 goodMSketch.h 所依赖的全局变量
unordered_map<string, int> allflowname;

struct Node {
    string x;
    int y;
};

Node q[100005], p[100005];

int cmp(Node a, Node b) {
    return a.y > b.y;
}

string mergename[10][10][MAX_MEM + 10];
int mergeresult1[10][10][MAX_MEM + 10];
int mergeresult2[10][10][MAX_MEM + 10];
int mergeresult3[10][10][MAX_MEM + 10];

int totalnum[10];

#include "goodMSketch.h"

using Clock = std::chrono::steady_clock;

// 13字节记录中，仅前4字节参与流ID区分
// 其余9字节固定补零，以兼容原版 KEY_LEN=13
std::string make_key(const char* record) {
    std::string key(KEY_LEN, '\0');
    std::memcpy(&key[0], record, 4);
    return key;
}

// 将候选项的前4字节按小端序转换成整数ID
uint32_t key_to_id(const std::string& key) {
    if (key.size() != KEY_LEN) {
        throw std::runtime_error("Invalid key length");
    }

    const unsigned char* p =
        reinterpret_cast<const unsigned char*>(key.data());

    return
        static_cast<uint32_t>(p[0]) |
        (static_cast<uint32_t>(p[1]) << 8) |
        (static_cast<uint32_t>(p[2]) << 16) |
        (static_cast<uint32_t>(p[3]) << 24);
}

int main(int argc, char* argv[]) {
    if (argc != 5) {
        std::cerr
            << "Usage: hh_runner.exe "
            << "<data_path> <threshold> "
            << "<bucket_num> <phi>\n";
        return 1;
    }

    try {
        const char* data_path = argv[1];

        int threshold = std::stoi(argv[2]);
        int bucket_num = std::stoi(argv[3]);
        double phi = std::stod(argv[4]);

        if (threshold <= 0 ||
            bucket_num <= 0 ||
            phi <= 0.0 ||
            phi >= 1.0) {
            std::cerr << "Invalid arguments\n";
            return 1;
        }

        // 固定实验配置
        depth = 6;
        hashnum = 1;
        lock_thre = 0.5;
        node_num = 1;

        // 固定 RAP 替换策略的随机性
        std::srand(13);

        std::ifstream input(data_path, std::ios::binary);

        if (!input) {
            std::cerr << "Cannot open dataset\n";
            return 1;
        }

        // 先读取数据，不将文件I/O计入插入耗时
        std::vector<std::string> keys;
        char record[KEY_LEN];

        while (input.read(record, sizeof(record))) {
            keys.push_back(make_key(record));
        }

        if (input.gcount() != 0 || input.bad()) {
            std::cerr << "Invalid or incomplete dataset\n";
            return 1;
        }

        const uint64_t total_records = keys.size();

        MSketch sketch(
            static_cast<unsigned int>(bucket_num),
            phi
        );

        // 原版构造函数未初始化全部 counter
        // 必须调用 clear()
        sketch.clear();

        const size_t memory_bytes =
            sketch.GetMemoryBytes();

        // 仅测量Sketch插入过程
        auto insert_start = Clock::now();

        for (const auto& key : keys) {
            sketch.Insert(key);
        }

        auto insert_end = Clock::now();

        double insert_seconds =
            std::chrono::duration<double>(
                insert_end - insert_start
            ).count();

        double insert_mpps =
            insert_seconds > 0.0
                ? total_records / insert_seconds / 1e6
                : 0.0;

        // 1000次重复测量HH候选提取时间
        constexpr int QUERY_REPEATS = 1000;

        std::vector<std::pair<std::string, int>> candidates;
        volatile size_t query_sink = 0;

        auto query_start = Clock::now();

        for (int r = 0; r < QUERY_REPEATS; ++r) {
            candidates = sketch.GetCandidates(threshold);
            query_sink += candidates.size();
        }

        auto query_end = Clock::now();

        double query_ms =
            std::chrono::duration<double, std::milli>(
                query_end - query_start
            ).count() / QUERY_REPEATS;

        // 输出所有HH候选项
        // stdout: key frequency
        for (const auto& candidate : candidates) {
            uint32_t id = key_to_id(candidate.first);

            std::cout
                << id << " "
                << candidate.second << "\n";
        }

        // stderr: 性能指标及参数
        std::cerr << std::fixed << std::setprecision(6);

        std::cerr << "BUCKET_NUM="
                  << bucket_num << "\n";

        std::cerr << "BUCKET_BYTES="
                  << MSketch::GetBucketBytes() << "\n";

        std::cerr << "MEMORY_BYTES="
                  << memory_bytes << "\n";

        std::cerr << "TOTAL_RECORDS="
                  << total_records << "\n";

        std::cerr << "INSERT_MPPS="
                  << insert_mpps << "\n";

        std::cerr << "HH_QUERY_MS="
                  << query_ms << "\n";

        return 0;
    }
    catch (const std::exception& e) {
        std::cerr << "ERROR=" << e.what() << "\n";
        return 1;
    }
}
