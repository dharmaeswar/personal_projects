// Observability implementation.
#include "metrics.h"

#include <algorithm>
#include <sstream>

namespace bid {

void Metrics::RecordLatencyUs(std::uint64_t latency_us) {
    std::size_t bucket = kLatencyBucketsUs.size();  // overflow bucket
    for (std::size_t i = 0; i < kLatencyBucketsUs.size(); ++i) {
        if (latency_us <= kLatencyBucketsUs[i]) {
            bucket = i;
            break;
        }
    }
    buckets_[bucket].fetch_add(1, std::memory_order_relaxed);
    std::lock_guard<std::mutex> lock(samples_mu_);
    samples_.push_back(latency_us);
}

void Metrics::RecordBid() { bids_.fetch_add(1, std::memory_order_relaxed); }

void Metrics::RecordNoBid(NoBidReason reason) {
    switch (reason) {
        case NoBidReason::kNoTargeting:
            no_bid_targeting_.fetch_add(1, std::memory_order_relaxed);
            break;
        case NoBidReason::kBudgetExhausted:
            no_bid_budget_.fetch_add(1, std::memory_order_relaxed);
            break;
        case NoBidReason::kBelowFloor:
            no_bid_floor_.fetch_add(1, std::memory_order_relaxed);
            break;
        case NoBidReason::kNone:
            break;
    }
}

void Metrics::RecordProcessed() { processed_.fetch_add(1, std::memory_order_relaxed); }

std::uint64_t Metrics::Percentile(double p) const {
    std::vector<std::uint64_t> copy;
    {
        std::lock_guard<std::mutex> lock(samples_mu_);
        copy = samples_;
    }
    if (copy.empty()) return 0;
    std::sort(copy.begin(), copy.end());
    std::size_t idx = static_cast<std::size_t>(p * static_cast<double>(copy.size() - 1));
    return copy[idx];
}

std::uint64_t Metrics::BucketCount(std::size_t i) const {
    if (i >= buckets_.size()) return 0;
    return buckets_[i].load(std::memory_order_relaxed);
}

std::uint64_t Metrics::Samples() const {
    std::lock_guard<std::mutex> lock(samples_mu_);
    return samples_.size();
}

std::string Metrics::ToJson() const {
    std::ostringstream out;
    out << "{\"processed\":" << processed() << ",\"bids\":" << bids()
        << ",\"no_bid_targeting\":" << no_bid_targeting()
        << ",\"no_bid_budget\":" << no_bid_budget()
        << ",\"no_bid_floor\":" << no_bid_floor()
        << ",\"latency_us\":{\"p50\":" << p50_us() << ",\"p95\":" << p95_us()
        << ",\"p99\":" << p99_us() << "},\"p99_alert\":" << (P99Alert() ? "true" : "false")
        << "}";
    return out.str();
}

}  // namespace bid
