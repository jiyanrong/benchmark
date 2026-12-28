#include <cstddef>
#include <iostream>

#include "space-saving.h"

unsigned long long Parent::live_count_ = 0;
unsigned long long Parent::peak_count_ = 0;

Parent::Parent()
    : left_(NULL), right_(NULL),
      child_(NULL), value_(0) {

  ++live_count_;

  if (live_count_ > peak_count_) {
    peak_count_ = live_count_;
  }
}

Parent::~Parent() {
  --live_count_;
}

void Parent::Add(Child* c) {
  c->parent_ = this;
  if (child_ == NULL) {
    child_ = c;
    c->next_ = c;
    return;
  }
  c->next_ = child_->next_;
  child_->next_ = c;
  child_ = c;
}
Child::Child()
    : parent_(NULL), next_(NULL), element_(0), error_(0) {}

void Child::Detach(Parent** smallest, HashMap* map) {
  if (next_ == this) {
    if (parent_ == *smallest) {
      *smallest = parent_->right_;
      parent_->right_->left_ = NULL;
      delete parent_;
      return;
    }
    parent_->right_->left_ = parent_->left_;
    parent_->left_->right_ = parent_->right_;
    delete parent_;
    return;
  }
  if (parent_->child_ == next_) {
    parent_->child_ = this;
  }
  unsigned long long temp = element_;
  element_ = next_->element_;
  next_->element_ = temp;
  unsigned long long temp_error = error_;
  error_ = next_->error_;
  next_->error_ = temp_error;
  
if (element_) {
    unsigned long long index;

    if (!map->Find(element_, &index)) {
        std::cerr << "ERROR: HashMap lost element "
                  << element_ << std::endl;
        std::exit(1);
    }

    map->values_[index] = this;
}

if (next_->element_) {
    unsigned long long index;

    if (!map->Find(next_->element_, &index)) {
        std::cerr << "ERROR: HashMap lost next element "
                  << next_->element_ << std::endl;
        std::exit(1);
    }

    map->values_[index] = next_;
}
  next_ = next_->next_;
}


SpaceSaving::SpaceSaving(const unsigned long long& num_counters) {
  map_ = new HashMap(num_counters, 0.75);
  smallest_ = new Parent();
  largest_ = smallest_;
  for (unsigned long long i = 0; i < num_counters; ++i) {
    smallest_->Add(new Child());
  }
}

SpaceSaving::SpaceSaving(HashMap* map) {
  map_ = map;
  smallest_ = new Parent();
  largest_ = smallest_;
  for (unsigned long long i = 0; i < map->size_; ++i) {
    if (map->keys_[i] != 0) {
      smallest_->Add(map->values_[i]);
    }
  }
}

SpaceSaving::~SpaceSaving() {
  for (unsigned long long i = 0; i < map_->size_; ++i) {
    if (map_->keys_[i] != 0) {
      delete map_->values_[i];
    }
  }
  while (smallest_ != NULL) {
    Parent* tmp = smallest_->right_;
    delete smallest_;
    smallest_ = tmp;
  }
  delete map_;
}

void SpaceSaving::Increment(Child* bucket) {
  unsigned long long count = bucket->parent_->value_ + 1;
  Parent* next = bucket->parent_->right_;
  if (next != NULL && next->value_ == count) {
    Child* temp = bucket->next_;
    bucket->Detach(&smallest_, map_);
    next->Add(temp);
  } else if (bucket->next_ == bucket) {
    bucket->parent_->value_ = count;
  } else {
    Child* temp = bucket->next_;
    bucket->Detach(&smallest_, map_);
    bucket = temp;
    Parent* p = new Parent();
    p->left_ = bucket->parent_;
    p->value_ = count;
    bucket->parent_->right_ = p;
    if (next != NULL) {
      p->right_ = next;
      next->left_ = p;
    } else {
      largest_ = p;
    }
    p->Add(bucket);
  }
}

void SpaceSaving::Process(const unsigned long long& element) {
    // 当前 HashMap 使用0作为空槽标记，不能直接存储ID=0
    if (element == 0) {
        std::cerr << "Error: element ID 0 is unsupported."
                  << std::endl;
        std::exit(1);
    }

    unsigned long long index;

    if (!map_->Find(element, &index)) {
        Child* bucket = smallest_->child_;

        // 只有Child已经保存元素时，才删除旧映射
        if (bucket->element_ != 0) {
            map_->Remove(bucket->element_);
        }

        bucket->error_ = bucket->parent_->value_;

      bucket->element_ = element;
      map_->Insert(element, bucket);
      Increment(bucket);

    } else {
        Increment(map_->values_[index]);
    }
}

void SpaceSaving::ExtractTop(const unsigned long long output_counters, HashMap* map) {
  unsigned long long count = 0;
  while(true) {
    Child* c = largest_->child_;
    do {
      Child* c2 = new Child();
      c2->element_ = c->element_;
      map->Insert(c->element_, c2);
      ++count;
      if (count == output_counters) break;
      c = c->next_;
    } while (c != largest_->child_);
    if (count == output_counters) break;
    largest_ = largest_->left_;
    if (largest_->value_ == 0) break;
  }
}

void SpaceSaving::Print(char** ngrams) {
  unsigned long long index;
  while (largest_ != NULL) {
    Child* c = largest_->child_;
    do {
      map_->Find(c->element_, &index);
      c = c->next_;
      std::cout << ngrams[index] << "\t" << largest_->value_ << std::endl;
    } while (c != largest_->child_);
    largest_ = largest_->left_;
  }
}
