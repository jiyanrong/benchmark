#include <iostream>
#include "space-saving.h"
#include "hash-map.h"

int main() {
    std::cout << "HashMap: "
              << sizeof(HashMap) << " bytes\n";

    std::cout << "Parent: "
              << sizeof(Parent) << " bytes\n";

    std::cout << "Child: "
              << sizeof(Child) << " bytes\n";

    std::cout << "SpaceSaving: "
              << sizeof(SpaceSaving) << " bytes\n";

    return 0;
}