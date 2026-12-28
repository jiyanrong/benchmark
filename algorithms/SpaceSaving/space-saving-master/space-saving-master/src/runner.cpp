#include <fstream>
#include <sstream>
#include <stdio.h>
#include <stdlib.h>
#include <iostream>
#include <string>
#include <chrono>
#include <vector>
#include "hasher.h"
#include "space-saving.h"
#include "hash-map.h"
#include <cstdint>
#include <cstring>
#include <iomanip>



int FirstPass(char* filename, Hasher* hasher, SpaceSaving* space_saving) {
    std::ifstream is(filename, std::ios::binary);

    if (!is.is_open()) {
        std::cerr << "Invalid file name." << std::endl;
        return -1;
    }

    constexpr size_t RECORD_SIZE = 13;
    constexpr size_t BATCH_RECORDS = 100000;

    char buffer[RECORD_SIZE * BATCH_RECORDS];
    uint32_t element;

    unsigned long long insert_count = 0;
    double insert_seconds = 0.0;

    while (true) {
        // 第一阶段：读取一批数据，不计入插入时间
        is.read(buffer, sizeof(buffer));

        std::streamsize bytes_read = is.gcount();
        size_t records_read =
            static_cast<size_t>(bytes_read) / RECORD_SIZE;

        if (records_read == 0) {
            break;
        }

        // 第二阶段：只对这一批数据的处理过程计时
        auto start = std::chrono::steady_clock::now();

        for (size_t i = 0; i < records_read; ++i) {
            std::memcpy(
                &element,
                buffer + i * RECORD_SIZE,
                sizeof(element)
            );

            space_saving->Process(
                static_cast<unsigned long long>(element) + 1ULL
            );
        }

        auto end = std::chrono::steady_clock::now();

        insert_seconds +=
            std::chrono::duration<double>(end - start).count();

        insert_count += records_read;

        if (bytes_read < static_cast<std::streamsize>(sizeof(buffer))) {
            break;
        }
    }

    is.close();

    double insert_mpps = insert_seconds > 0.0
        ? static_cast<double>(insert_count) / insert_seconds / 1e6
        : 0.0;

    // 输出到 stderr，避免影响 Python 读取候选 HH
    std::cerr << "INSERT_MPPS=" << insert_mpps << std::endl;

    return 0;
}


int SecondPass(char* filename, Hasher* hasher, SpaceSaving* space_saving, const long long& output_counters) {
  HashMap* map = new HashMap(output_counters, 0.75);
  space_saving->ExtractTop(output_counters, map);
  delete space_saving;
  space_saving = new SpaceSaving(map);
  char** ngrams = new char*[map->size_];
  for (unsigned long long i = 0; i < map->size_; ++i) {
    ngrams[i] = NULL;
  }
  hasher->Clear();
  unsigned int buffer_size = 104857600;  // 100MiB
  std::ifstream is;
  is.open(filename, std::ios::binary);
  if (!is.is_open()) {
    std::cout << "Invalid file name." << std::endl;
    return -1;
  }
  is.seekg(0, std::ios::end);
  unsigned long long len = is.tellg();
  if (len < buffer_size) buffer_size = len;
  char* buffer = new char[buffer_size];
  is.seekg(0, std::ios::beg);
  unsigned long long pos = 0;
  unsigned long long index;
  while (pos < len) {
    is.read(buffer, buffer_size);
    unsigned long long lim = buffer_size;
    if (pos + buffer_size > len) lim = len - pos;
    for (unsigned long long i = 0; i < lim; ++i) {
      if (map->Find(hasher->Hash(buffer[i]), &index)) {
        if (ngrams[index] == NULL) {
          ngrams[index] = hasher->GetString();
        }
        space_saving->Increment(map->values_[index]);
      }
    }
    pos += buffer_size;
  }
  is.close();
  delete[] buffer;
  space_saving->Print(ngrams);
  for (unsigned long long i = 0; i < map->size_; ++i) {
    if (ngrams[i] != NULL) delete[] ngrams[i];
  }
  delete[] ngrams;
  delete hasher;
  delete space_saving;
  return 0;
}

int main (int argc, char* argv[]) {
    
  if (argc != 6) {
    std::cout << "Four command-line arguments expected:" << std::endl;
    std::cout << "(1) file name" << std::endl;
    std::cout << "(2) context size (integer > 0)" << std::endl;
    std::cout << "(3) number of internal counters (integer > 0)" << std::endl;
    std::cout << "(4) number of output counters (integer > 0 and <= number of internal buckets)" << std::endl;
    return -1;
  }
  long long context_size = atol(argv[2]);
  long long internal_counters = atol(argv[3]);
  long long output_counters = atol(argv[4]);
  unsigned long long hh_threshold = std::strtoull(argv[5], nullptr, 10);
  if (context_size <= 0 || internal_counters <= 0 || output_counters <= 0 || output_counters > internal_counters) {
    std::cout << "Invalid argument." << std::endl;
    return -1;
  }
  Hasher* hasher = new Hasher(context_size);
  SpaceSaving* space_saving = new SpaceSaving(internal_counters);
  
std::cerr << "[DIAG] FirstPass START" << std::endl;

int result = FirstPass(argv[1], hasher, space_saving);

std::cerr << "[DIAG] FirstPass END" << std::endl;

if (result != 0) return result;
std::cerr << "Parent current: "
          << Parent::live_count_ << std::endl;

std::cerr << "Parent peak: "
          << Parent::peak_count_ << std::endl;

std::cerr << "Child count: "
          << internal_counters << std::endl;

std::cerr << "HashMap slots: "
          << space_saving->map_->size_ << std::endl;


    // 测量 HH 候选项提取时间
    struct HHResult {
        unsigned long long id;
        unsigned long long count;
        unsigned long long error;
    };

    std::vector<HHResult> candidates;
    candidates.reserve(output_counters);

    
    // 重复查询1000次，计算平均候选项提取时间
    constexpr int QUERY_REPEATS = 1000;

    volatile unsigned long long query_sink = 0;
    std::cerr << "[DIAG] Query START" << std::endl;
    auto query_start = std::chrono::steady_clock::now();

    for (int repeat = 0; repeat < QUERY_REPEATS; ++repeat) {
        candidates.clear();

        for (unsigned long long i = 0;
             i < space_saving->map_->size_; ++i) {

            if (space_saving->map_->keys_[i] != 0) {
    unsigned long long id =
        space_saving->map_->keys_[i] - 1ULL;

    unsigned long long count =
        space_saving->map_->values_[i]->parent_->value_;

    unsigned long long error =
        space_saving->map_->values_[i]->error_;

    candidates.push_back({id, count, error});
}
        }

        query_sink += candidates.size();
    }

    auto query_end = std::chrono::steady_clock::now();
    std::cerr << "[DIAG] Query END" << std::endl;
    double hh_query_ms =
        std::chrono::duration<double, std::milli>(
            query_end - query_start
        ).count() / QUERY_REPEATS;

    std::cerr << std::fixed << std::setprecision(6)
              << "HH_QUERY_MS=" << hh_query_ms << std::endl;

    // 计时结束后再输出，不影响原有 Python 解析
    for (const auto& item : candidates) {
        std::cout << item.id << "\t"
                  << item.count << "\t"
                  << item.error << "\n";
    }

delete space_saving;
delete hasher;
return 0;

}
