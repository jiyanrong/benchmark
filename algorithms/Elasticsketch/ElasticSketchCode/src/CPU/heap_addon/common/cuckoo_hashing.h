#ifndef STREAMMEASUREMENTSYSTEM_CUCKOO_HASHING_H
#define STREAMMEASUREMENTSYSTEM_CUCKOO_HASHING_H

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <stdexcept>
#include "BOBHash32.h"

namespace cuckoo {
template<uint32_t keylen, int capacity, int d = 4>
class CuckooHashing
{
    struct KVPair
    {
        uint8_t key[keylen];
        uint32_t val;
        bool occupied;

        KVPair()
        {
            memset(key, 0, keylen);
            val = 0;
            occupied = false;
        }

        KVPair(const KVPair & b)
        {
            memcpy(key, b.key, keylen);
            val = b.val;
            occupied = b.occupied;
        }

        bool is_empty()
        {
            return !occupied;
        }

        bool is_key_match(const uint8_t * n_key)
        {
            return occupied && memcmp(key, n_key, keylen) == 0;
        }

        void set(const uint8_t * i_key, uint32_t i_val)
        {
            memcpy(key, i_key, keylen);
            val = i_val;
            occupied = true;
        }
    };

    constexpr static uint32_t w = capacity / d;
    KVPair buckets[w][d];
    BOBHash32 * hashs[2];

public:
    CuckooHashing()
    {
        int seed_a = 211;
        int seed_b = 397;
        hashs[0] = new BOBHash32(uint32_t(seed_a));
        hashs[1] = new BOBHash32(uint32_t(seed_b));
    }

    bool insert(uint8_t * key, uint32_t val, int from_k = -1, int remained = 5)
    {
        if (remained == 0)
            return false;
        uint32_t hv[2];
        for (int k = 0; k < 2; ++k) {
            hv[k] = hashs[k]->run((const char *)key, keylen) % w;
            if (k == from_k)
                continue;
            for (int i = 0; i < d; ++i) {
                if (buckets[hv[k]][i].is_empty()) {
                    buckets[hv[k]][i].set(key, val);
                    return true;
                }
            }

        }

        // find a path
        for (int k = 0; k < 2; ++k) {
            uint32_t nhv = hv[k];
            if (k == from_k)
                continue;
            for (int i = 0; i < d; ++i) {
                if (insert(buckets[nhv][i].key, buckets[nhv][i].val, k, remained - 1)) {
                    buckets[nhv][i].set(key, val);
                    return true;
                }
            }
        }

        return false;
    }

    uint32_t & operator[](uint8_t * key)
    {
        uint32_t hv[2];
        for (int k = 0; k < 2; ++k) {
            hv[k] = hashs[k]->run((const char *)key, keylen) % w;
            for (int i = 0; i < d; ++i) {
                if (buckets[hv[k]][i].is_key_match(key)) {
                    return buckets[hv[k]][i].val;
                }
            }
        }

        bool suc = insert(key, 0);
        if (!suc) {
            throw std::logic_error("Hash table is full.");
        }

        return (*this)[key];
    }

    bool query(uint8_t * key, uint32_t & val)
    {
        uint32_t hv[2];
        for (int k = 0; k < 2; ++k) {
            hv[k] = hashs[k]->run((const char *)key, keylen) % w;
            for (int i = 0; i < d; ++i) {
                if (buckets[hv[k]][i].is_key_match(key)) {
                    val = buckets[hv[k]][i].val;
                    return true;
                }
            }
        }

        return false;
    }

    bool find(uint8_t * key)
    {
        uint32_t val;
        return query(key, val);
    }

    bool erase(uint8_t * key)
    {
        uint32_t hv[2];
        for (int k = 0; k < 2; ++k) {
            hv[k] = hashs[k]->run((const char *)key, keylen) % w;
            for (int i = 0; i < d; ++i) {
                if (buckets[hv[k]][i].is_key_match(key)) {
                    buckets[hv[k]][i].occupied = false;
                    return true;
                }
            }
        }

        return false;
    }

    ~CuckooHashing()
    {
        for (int i = 0; i < 2; ++i) {
            delete hashs[i];
        }
    }
};
}

#endif //STREAMMEASUREMENTSYSTEM_CUCKOO_HASHING_H
