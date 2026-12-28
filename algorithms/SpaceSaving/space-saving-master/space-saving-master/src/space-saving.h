#ifndef SPACE_SAVING_H
#define SPACE_SAVING_H

#include "hash-map.h"

class Child;


class Parent {
 public:
  Parent();
  ~Parent();

  void Add(Child* c);

  // 统计当前Parent数量及历史峰值
  static unsigned long long live_count_;
  static unsigned long long peak_count_;

  Parent* left_;
  Parent* right_;
  Child* child_;
  unsigned long long value_;
};


class Child {
 public:
  Child();
  void Detach(Parent** smallest, HashMap* map);
  Parent* parent_;
  Child* next_;
  unsigned long long element_;
  unsigned long long error_;
};
class SpaceSaving {
 public:
  SpaceSaving(const unsigned long long& num_counters);
  SpaceSaving(HashMap* map);
  ~SpaceSaving();

  void Process(const unsigned long long& element);
  void Increment(Child* bucket);
  void ExtractTop(
      const unsigned long long output_counters,
      HashMap* map
  );
  void Print(char** ngrams);

  HashMap* map_;
  Parent* smallest_;
  Parent* largest_;
};

#endif