// Observability: latency histogram, counters, alerts, JSON snapshot.
//
// The observability stack for the bid engine, in miniature: every
// auction records its end-to-end latency, bids and no-bid reasons are
// counted, and a p99 latency budget raises an alert the way an on-call
// page would. All values are synthetic measurements of this process.
#pragma once

#include <array>
#include <atomic>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

#include "auction.h"

namespace bid {

// Microsecond latency buckets; the last bucket is the overflow bucket.
constexpr std::array<std::uint64_t, 9> kLatencyBucketsUs = {1, 5, 10, 25, 50,
                                                            100, 250, 500, 1000};

class Metrics {
public:
    explicit Metrics(std::uint64_t p99_budget_us = 1000)
        : p99_budget_us_(p99_budget_us) {}

    void RecordLatencyUs(std::uint64_t latency_us);
    void RecordBid();
    void RecordNoBid(NoBidReason reason);
    void RecordProcessed();

    std::uint64_t processed() const { return processed_.load(); }
    std::uint64_t bids() const { return bids_.load(); }
    std::uint64_t no_bid_targeting() const { return no_bid_targeting_.load(); }
    std::uint64_t no_bid_budget() const { return no_bid_budget_.load(); }
    std::uint64_t no_bid_floor() const { return no_bid_floor_.load(); }

    // Percentile over recorded samples (0 if none). Thread-safe snapshot.
    std::uint64_t Percentile(double p) const;
    std::uint64_t p50_us() const { return Percentile(0.50); }
    std::uint64_t p95_us() const { return Percentile(0.95); }
    std::uint64_t p99_us() const { return Percentile(0.99); }

    // True when p99 is over the alert budget — the on-call signal.
    bool P99Alert() const { return p99_us() > p99_budget_us_; }

    std::uint64_t BucketCount(std::size_t i) const;
    std::uint64_t Samples() const;

    // One-line JSON snapshot for logs / dashboards.
    std::string ToJson() const;

private:
    std::uint64_t p99_budget_us_;
    std::atomic<std::uint64_t> processed_{0};
    std::atomic<std::uint64_t> bids_{0};
    std::atomic<std::uint64_t> no_bid_targeting_{0};
    std::atomic<std::uint64_t> no_bid_budget_{0};
    std::atomic<std::uint64_t> no_bid_floor_{0};

    // Samples are kept for exact percentiles; guarded because workers
    // record concurrently. (A production system would use a fixed
    // histogram + HDR sketch; this keeps the math exact and auditable.)
    mutable std::mutex samples_mu_;
    std::vector<std::uint64_t> samples_;
    std::array<std::atomic<std::uint64_t>, kLatencyBucketsUs.size() + 1> buckets_{};
};

}  // namespace bid
