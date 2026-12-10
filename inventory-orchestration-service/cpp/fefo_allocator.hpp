// FEFO (first-expiry, first-out) lot allocator — C++17 core.
//
// The same allocation rule the Python pharma layer enforces in SQL,
// expressed as a small dependency-free C++ component of the kind a
// backend/desktop service would link directly: given lots for one SKU
// and an order quantity, draw earliest-expiry first, skip expired and
// quarantined lots, and report a partial allocation instead of padding.
// Dates are ISO YYYY-MM-DD strings, which order lexicographically.
#pragma once

#include <algorithm>
#include <string>
#include <vector>

namespace fefo {

struct Lot {
    std::string lot_id;
    long qty_on_hand;
    std::string expiry;  // ISO date
    bool quarantined = false;
};

struct AllocationLine {
    std::string lot_id;
    long qty;
    std::string expiry;
};

inline std::vector<AllocationLine> allocate(std::vector<Lot> lots, long qty,
                                            const std::string& today) {
    std::vector<AllocationLine> result;
    if (qty <= 0) return result;
    std::sort(lots.begin(), lots.end(), [](const Lot& a, const Lot& b) {
        if (a.expiry != b.expiry) return a.expiry < b.expiry;
        return a.lot_id < b.lot_id;
    });
    long remaining = qty;
    for (const Lot& lot : lots) {
        if (remaining <= 0) break;
        if (lot.quarantined || lot.qty_on_hand <= 0 || lot.expiry < today)
            continue;
        long take = std::min(remaining, lot.qty_on_hand);
        result.push_back({lot.lot_id, take, lot.expiry});
        remaining -= take;
    }
    return result;
}

}  // namespace fefo
