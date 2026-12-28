
#include <iostream>
#include <malloc.h>

#include "space-saving.h"
#include "hash-map.h"

int main() {
    Child* c = new Child();
    Parent* p = new Parent();
    HashMap* h = new HashMap(70, 0.75);

    std::cout << "sizeof(Child): "
              << sizeof(Child) << std::endl;

    std::cout << "sizeof(Parent): "
              << sizeof(Parent) << std::endl;

    std::cout << "sizeof(HashMap): "
              << sizeof(HashMap) << std::endl;
              std::cout << "_msize(Child): "
          << _msize(c) << std::endl;

    std::cout << "_msize(Parent): "
          << _msize(p) << std::endl;

    std::cout << "_msize(HashMap): "
          << _msize(h) << std::endl;
          std::cout << "HashMap slots: "
          << h->size_ << std::endl;

    std::cout << "keys array bytes: "
          << _msize(h->keys_) << std::endl;

    std::cout << "values array bytes: "
          << _msize(h->values_) << std::endl;

    delete c;
    delete p;
    delete h;

    return 0;
}
