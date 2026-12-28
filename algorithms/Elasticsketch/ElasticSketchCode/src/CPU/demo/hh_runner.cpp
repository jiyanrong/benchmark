#include <stdio.h>
#include <stdlib.h>
#include <unordered_map>
#include <vector>
#include <fstream>
#include <chrono>
#include <iomanip>
#include <utility>
#include "../elastic/ElasticSketch.h"
using namespace std;

#define START_FILE_NO 1
#define END_FILE_NO 1


struct FIVE_TUPLE{	char key[13];	};
typedef vector<FIVE_TUPLE> TRACE;
TRACE traces[END_FILE_NO - START_FILE_NO + 1];


void ReadInTraces(const char* filename)
{
    FILE* fin = fopen(filename, "rb");

    if (fin == nullptr) {
        std::cerr << "Cannot open dataset: "
                  << filename << std::endl;
        exit(1);
    }

    traces[0].clear();

    FIVE_TUPLE record;

    while (fread(&record, 1, 13, fin) == 13) {
        traces[0].push_back(record);
    }

    fclose(fin);

    std::cerr << "Successfully read "
              << traces[0].size()
              << " records from "
              << filename << std::endl;
}

int main(int argc, char* argv[])
{
    if (argc != 3) {
    std::cerr << "Usage: hh_runner.exe <dataset_path> <hh_threshold>" << std::endl;
    return 1;
}

int hh_threshold = std::atoi(argv[2]);

if (hh_threshold <= 0) {
    std::cerr << "Invalid HH threshold" << std::endl;
    return 1;
}

    ReadInTraces(argv[1]);


#ifndef TOTAL_KB
#define TOTAL_KB 16
#endif

#ifndef HEAVY_RATIO
#define HEAVY_RATIO 25
#endif
#ifndef LIGHT_BYTES
#define LIGHT_BYTES 1024
#endif

#define TOT_MEM_IN_BYTES (BUCKET_NUM * 64 + LIGHT_BYTES)

#ifndef BUCKET_NUM
#define BUCKET_NUM 1
#endif

ElasticSketch<BUCKET_NUM, TOT_MEM_IN_BYTES> *elastic = NULL;

std::cerr << "ELASTIC_OBJECT_BYTES="
          << sizeof(ElasticSketch<BUCKET_NUM, TOT_MEM_IN_BYTES>)
          << std::endl;
          std::cerr << "ELASTIC_HASH_BYTES="
          << sizeof(BOBHash32)
          << std::endl;

std::cerr << "ELASTIC_MEMORY_BYTES="
          << sizeof(ElasticSketch<BUCKET_NUM, TOT_MEM_IN_BYTES>)
             + sizeof(BOBHash32)
          << std::endl;
		  std::cerr << "TOTAL_KB=" << TOTAL_KB << std::endl;
std::cerr << "HEAVY_RATIO=" << HEAVY_RATIO << std::endl;
std::cerr << "BUCKET_NUM=" << BUCKET_NUM << std::endl;
std::cerr << "LIGHT_BYTES="
          << TOT_MEM_IN_BYTES - BUCKET_NUM * 64
          << std::endl;

for(int datafileCnt = START_FILE_NO; datafileCnt <= END_FILE_NO; ++datafileCnt)
{
		unordered_map<string, int> Real_Freq;
		elastic = new ElasticSketch<BUCKET_NUM, TOT_MEM_IN_BYTES>();

		
int packet_cnt = (int)traces[datafileCnt - 1].size();

// 仅统计 Sketch 插入操作，不包含真实频率统计
auto insert_start = std::chrono::steady_clock::now();

for (int i = 0; i < packet_cnt; ++i)
{
    elastic->insert(
        (uint8_t*)(traces[datafileCnt - 1][i].key)
    );
}

auto insert_end = std::chrono::steady_clock::now();

double insert_seconds =
    std::chrono::duration<double>(
        insert_end - insert_start
    ).count();

double insert_mpps =
    insert_seconds > 0
    ? packet_cnt / insert_seconds / 1000000.0
    : 0.0;

std::cerr << std::fixed << std::setprecision(6)
          << "INSERT_MPPS=" << insert_mpps
          << std::endl;

// 真实频率统计放在计时区域之外
for (int i = 0; i < packet_cnt; ++i)
{
    string str(
        (const char*)(traces[datafileCnt - 1][i].key),
        4
    );
    Real_Freq[str]++;
}


		double ARE = 0;
		for(unordered_map<string, int>::iterator it = Real_Freq.begin(); it != Real_Freq.end(); ++it)
		{
			uint8_t key[4];
			memcpy(key, (it->first).c_str(), 4);
			int est_val = elastic->query(key);
			int dist = std::abs(it->second - est_val);
			ARE += dist * 1.0 / (it->second);
		}
		ARE /= (int)Real_Freq.size();

		


vector<pair<string, int>> heavy_hitters;

// 重复查询1000次，降低单次计时误差
constexpr int QUERY_REPEATS = 1000;

auto query_start = std::chrono::steady_clock::now();

for (int r = 0; r < QUERY_REPEATS; ++r)
{
    vector<pair<string, int>> temp_results;

    elastic->get_heavy_hitters(
        hh_threshold,
        temp_results
    );

    // 只保留最后一次的查询结果
    if (r == QUERY_REPEATS - 1)
    {
        heavy_hitters = std::move(temp_results);
    }
}

auto query_end = std::chrono::steady_clock::now();

double hh_query_ms =
    std::chrono::duration<double, std::milli>(
        query_end - query_start
    ).count() / QUERY_REPEATS;

std::cerr << std::fixed << std::setprecision(6)
          << "HH_QUERY_MS=" << hh_query_ms
          << std::endl;

     
for (const auto& item : heavy_hitters)
{
    uint32_t id;
    memcpy(&id, item.first.data(), 4);

    std::cout << id << " " << item.second << "\n";
}
for (const auto& item : heavy_hitters)
{
    uint32_t id;
    memcpy(&id, item.first.data(), 4);

    std::cout << id << " " << item.second << "\n";
}


		delete elastic;
		Real_Freq.clear();
	}
}	