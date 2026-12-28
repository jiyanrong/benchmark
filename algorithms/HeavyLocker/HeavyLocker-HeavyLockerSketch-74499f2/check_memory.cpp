#include <iostream>
#include <string>
#include <cstddef>

#define maxdepth 20

struct bucket_t {
    std::string fingerprint[maxdepth];
    int counter[maxdepth];
    bool lock_bit = 0;
};

int main() {
    std::cout << "STRING_BYTES="
              << sizeof(std::string) << std::endl;

    std::cout << "BUCKET_BYTES="
              << sizeof(bucket_t) << std::endl;

    std::cout << "BUCKET_ALIGN="
              << alignof(bucket_t) << std::endl;

    for (int memory_kb : {16, 32, 64}) {
        size_t budget = memory_kb * 1024;
        size_t max_buckets = budget / sizeof(bucket_t);

        std::cout << "MEMORY_KB=" << memory_kb
                  << " BUCKET_UPPER_BOUND=" << max_buckets
                  << std::endl;
    }

    return 0;
}