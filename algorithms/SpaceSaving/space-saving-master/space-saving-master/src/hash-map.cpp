#include "hash-map.h"
#include <iostream>
#include <cstdlib>

HashMap::HashMap(const unsigned long long& buckets, const double& load_factor) {
  size_ = 10 + (buckets / load_factor);
  keys_ = new unsigned long long[size_];
  values_ = new Child*[size_];
  half_ = size_ / 2;
  for (unsigned long long i = 0; i < size_; ++i) {
    keys_[i] = 0;
  }
}

HashMap::~HashMap() {
  delete[] keys_;
  delete[] values_;
}

void HashMap::Insert(const unsigned long long& key, Child* value) {
  unsigned long long i = key % size_;
  while (keys_[i] != 0) {
    i = (i == size_ - 1) ? 0 : i + 1;
  }
  keys_[i] = key;
  values_[i] = value;
}


void HashMap::Remove(const unsigned long long& key) {
    unsigned long long i = key % size_;

    // 找到需要删除的元素
    while (keys_[i] != 0 && keys_[i] != key) {
        i = (i + 1) % size_;
    }

    // 元素不存在
    if (keys_[i] == 0) {
        std::cerr << "ERROR: Remove cannot find key "
                  << key << std::endl;
        std::exit(1);
    }

    // 删除当前元素
    keys_[i] = 0;
    values_[i] = nullptr;

    // 重新插入后续探测链中的元素
    unsigned long long j = (i + 1) % size_;

    while (keys_[j] != 0) {
        unsigned long long old_key = keys_[j];
        Child* old_value = values_[j];

        keys_[j] = 0;
        values_[j] = nullptr;

        Insert(old_key, old_value);

        j = (j + 1) % size_;
    }
}


bool HashMap::Find(const unsigned long long& key, unsigned long long* index) {
  unsigned long long i = key % size_;
  while (true) {
    if (!keys_[i]) {
      return false;
    }
    if (keys_[i] == key) {
      *index = i;
      return true;
    }
    i = (i == size_ - 1) ? 0 : i + 1;
  }
  return false;
}
