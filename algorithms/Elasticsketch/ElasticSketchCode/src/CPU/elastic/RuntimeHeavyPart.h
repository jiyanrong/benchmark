#ifndef _RUNTIME_HEAVYPART_H_
#define _RUNTIME_HEAVYPART_H_

#include "param.h"
#include <cstdlib>
#include <stdexcept>



class RuntimeHeavyPart
{
public:
    int bucket_num;
    Bucket* buckets;

    explicit RuntimeHeavyPart(int n)
        : bucket_num(n), buckets(nullptr)
    {
        if (n <= 0)
            throw std::invalid_argument("bucket_num must be positive");

        void* ptr = nullptr;

#ifdef _WIN32
        ptr = _aligned_malloc(sizeof(Bucket) * bucket_num, 64);
        if (!ptr)
            throw std::bad_alloc();
#else
        if (posix_memalign(&ptr, 64, sizeof(Bucket) * bucket_num) != 0)
            throw std::bad_alloc();
#endif

        buckets = static_cast<Bucket*>(ptr);
        clear();
    }

    ~RuntimeHeavyPart()
    {
#ifdef _WIN32
        _aligned_free(buckets);
#else
        std::free(buckets);
#endif
    }

    RuntimeHeavyPart(const RuntimeHeavyPart&) = delete;
    RuntimeHeavyPart& operator=(const RuntimeHeavyPart&) = delete;

	void clear()
	{
		memset(buckets, 0, sizeof(Bucket) * bucket_num);
	}


/* insertion */
	int insert(uint8_t *key, uint8_t *swap_key, uint32_t &swap_val, uint32_t f = 1)
	{
		uint32_t fp;
		int pos = CalculateFP(key, fp);	

		/* find if there has matched bucket */
		const __m256i item = _mm256_set1_epi32((int)fp);
		__m256i *keys_p = (__m256i *)(buckets[pos].key);
		int matched = 0;

		__m256i a_comp = _mm256_cmpeq_epi32(item, keys_p[0]);
		matched = _mm256_movemask_ps((__m256)a_comp);
#ifdef FAIR_HH_V1
        // Exclude the guard and unused slots even when the incoming key is zero.
        matched &= 0x7f;
        if (fp == 0) {
            for (int j=0; j<MAX_VALID_COUNTER; ++j)
                if (!buckets[pos].val[j]) matched &= ~(1<<j);
        }
#endif

		/* if matched */
		if (matched != 0)
		{
			//return 32 if input is zero;
			int matched_index = _tzcnt_u32((uint32_t)matched);
			buckets[pos].val[matched_index] += f;
			return 0;
		}

		/* find the minimal bucket */
		const uint32_t mask_base = 0x7FFFFFFF;
		const __m256i *counters = (__m256i *)(buckets[pos].val);
		__m256 masks = (__m256)_mm256_set1_epi32(mask_base);
		__m256 results = (_mm256_and_ps(*(__m256*)counters, masks));
	    	__m256 mask2 = (__m256)_mm256_set_epi32(mask_base, 0, 0, 0, 0, 0, 0, 0);
	    	results = _mm256_or_ps(results, mask2);

	    	__m128i low_part = _mm_castps_si128(_mm256_extractf128_ps(results, 0));
	    	__m128i high_part = _mm_castps_si128(_mm256_extractf128_ps(results, 1));

	    	__m128i x = _mm_min_epi32(low_part, high_part);
	    	__m128i min1 = _mm_shuffle_epi32(x, _MM_SHUFFLE(0,0,3,2));
	    	__m128i min2 = _mm_min_epi32(x,min1);
	    	__m128i min3 = _mm_shuffle_epi32(min2, _MM_SHUFFLE(0,0,0,1));
	    	__m128i min4 = _mm_min_epi32(min2,min3);
	    	int min_counter_val = _mm_cvtsi128_si32(min4);

	    	const __m256i ct_item = _mm256_set1_epi32(min_counter_val);
	    	int ct_matched = 0;

	    	__m256i ct_a_comp = _mm256_cmpeq_epi32(ct_item, (__m256i)results);
	    	matched = _mm256_movemask_ps((__m256)ct_a_comp);
	    	int min_counter = _tzcnt_u32((uint32_t)matched);

	    /* if there has empty bucket */
		if(min_counter_val == 0)		// empty counter
		{
			buckets[pos].key[min_counter] = fp;
			buckets[pos].val[min_counter] = f;
			return 0;
		}

		/* update guard val and comparison */
		uint32_t guard_val = buckets[pos].val[MAX_VALID_COUNTER];
		guard_val = UPDATE_GUARD_VAL(guard_val);


#ifdef FAIR_HH_V1
        // Figure 7: evict at equality, without a narrow left shift.
        if (guard_val < 8ULL * GetCounterVal(min_counter_val))
#else
		if(!JUDGE_IF_SWAP(GetCounterVal(min_counter_val), guard_val))
#endif
		{
			buckets[pos].val[MAX_VALID_COUNTER] = guard_val;
			return 2;
		}

	
		memcpy(swap_key, &buckets[pos].key[min_counter], sizeof(uint32_t));
		swap_val = buckets[pos].val[min_counter];


		buckets[pos].val[MAX_VALID_COUNTER] = 0;


		buckets[pos].key[min_counter] = fp;
		buckets[pos].val[min_counter] = 0x80000001;

		return 1;
	}

	int quick_insert(uint8_t *key, uint32_t f = 1)
	{
		uint32_t fp;
		int pos = CalculateFP(key, fp);	

		const __m256i item = _mm256_set1_epi32((int)fp);
		__m256i *keys_p = (__m256i *)(buckets[pos].key);
		int matched = 0;

		__m256i a_comp = _mm256_cmpeq_epi32(item, keys_p[0]);
		matched = _mm256_movemask_ps((__m256)a_comp);

		if (matched != 0)
		{
			int matched_index = _tzcnt_u32((uint32_t)matched);
			buckets[pos].val[matched_index] += f;
			return 0;
		}


		const uint32_t mask_base = 0x7FFFFFFF;
		const __m256i *counters = (__m256i *)(buckets[pos].val);
		__m256 masks = (__m256)_mm256_set1_epi32(mask_base);
		__m256 results = (_mm256_and_ps(*(__m256*)counters, masks));
	    __m256 mask2 = (__m256)_mm256_set_epi32(mask_base, 0, 0, 0, 0, 0, 0, 0);
	    results = _mm256_or_ps(results, mask2);

	    __m128i low_part = _mm_castps_si128(_mm256_extractf128_ps(results, 0));
	    __m128i high_part = _mm_castps_si128(_mm256_extractf128_ps(results, 1));

	    __m128i x = _mm_min_epi32(low_part, high_part);
	    __m128i min1 = _mm_shuffle_epi32(x, _MM_SHUFFLE(0,0,3,2));
	    __m128i min2 = _mm_min_epi32(x,min1);
	    __m128i min3 = _mm_shuffle_epi32(min2, _MM_SHUFFLE(0,0,0,1));
	    __m128i min4 = _mm_min_epi32(min2,min3);
	    int min_counter_val = _mm_cvtsi128_si32(min4);

	    const __m256i ct_item = _mm256_set1_epi32(min_counter_val);
	    int ct_matched = 0;

	    __m256i ct_a_comp = _mm256_cmpeq_epi32(ct_item, (__m256i)results);
	    matched = _mm256_movemask_ps((__m256)ct_a_comp);
	    int min_counter = _tzcnt_u32((uint32_t)matched);


		if(min_counter_val == 0)		
		{
			buckets[pos].key[min_counter] = fp;
			buckets[pos].val[min_counter] = f;
			return 0;
		}


		uint32_t guard_val = buckets[pos].val[MAX_VALID_COUNTER];
		guard_val = UPDATE_GUARD_VAL(guard_val);

		if(!JUDGE_IF_SWAP(min_counter_val, guard_val))
		{
			buckets[pos].val[MAX_VALID_COUNTER] = guard_val;
			return 2;
		}


		buckets[pos].val[MAX_VALID_COUNTER] = 0;

		buckets[pos].key[min_counter] = fp;
		return 1;
	}

/* query */
	uint32_t query(uint8_t *key)
	{
		uint32_t fp;
		int pos = CalculateFP(key, fp);

		for(int i = 0; i < MAX_VALID_COUNTER; ++i)
			if(buckets[pos].key[i] == fp)
				return buckets[pos].val[i];

		return 0;
	}


/* interface */
	int get_memory_usage()
	{
		return bucket_num * sizeof(Bucket);
	}
	int get_bucket_num()
	{
		return bucket_num;
	}

private:
	int CalculateFP(uint8_t *key, uint32_t &fp)
	{
		memcpy(&fp, key, sizeof(fp));
		return CalculateBucketPos(fp) % bucket_num;
	}
};

#endif












