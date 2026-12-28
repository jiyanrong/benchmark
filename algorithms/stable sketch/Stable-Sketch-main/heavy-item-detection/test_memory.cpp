#include <iostream>
#include <cstdlib>
#include <malloc.h>

struct SBucket {
    int count;
    int stablecount;
    unsigned char key[8];
};

int main() {
    SBucket* p = (SBucket*)calloc(1, sizeof(SBucket));

    std::cout << "Bucket sizeof = " << sizeof(SBucket) << std::endl;
    std::cout << "Bucket malloc_usable_size = "
              << malloc_usable_size(p) << std::endl;

    free(p);
    return 0;
}
