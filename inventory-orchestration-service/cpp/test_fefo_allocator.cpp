// Self-contained tests for fefo_allocator.hpp (no test framework needed).
// Build & run: ./build.sh   (g++ -std=c++17 -Wall -Wextra)
#include <cassert>
#include <iostream>

#include "fefo_allocator.hpp"

int main() {
    const std::string today = "2026-12-10";
    std::vector<fefo::Lot> lots = {
        {"LOT-LATE", 100, "2027-06-01", false},
        {"LOT-EARLY", 40, "2027-01-15", false},
        {"LOT-EXPIRED", 500, "2026-01-01", false},
        {"LOT-QUAR", 500, "2027-02-01", true},
    };

    // FEFO order, split across lots.
    auto a = fefo::allocate(lots, 60, today);
    assert(a.size() == 2);
    assert(a[0].lot_id == "LOT-EARLY" && a[0].qty == 40);
    assert(a[1].lot_id == "LOT-LATE" && a[1].qty == 20);

    // Expired/quarantined never allocated; partial, not padded.
    auto b = fefo::allocate(lots, 10000, today);
    long total = 0;
    for (const auto& line : b) total += line.qty;
    assert(total == 140);

    // Non-positive quantity allocates nothing.
    assert(fefo::allocate(lots, 0, today).empty());

    std::cout << "fefo_allocator: all tests passed\n";
    return 0;
}
