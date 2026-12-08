// Bid engine: worker threads evaluate auctions against campaigns.
//
// Intake pushes auctions into per-worker ring buffers; each worker pops,
// evaluates every campaign, keeps the highest bid, and records latency
// and outcome in Metrics. Campaigns are shared read-only except for the
// atomic budget reservation inside Evaluate().
#pragma once

#include <atomic>
#include <cstdint>
#include <memory>
#include <thread>
#include <vector>

#include "auction.h"
#include "metrics.h"
#include "ring_buffer.h"

namespace bid {

struct EngineConfig {
    int workers = 4;
    std::uint64_t p99_budget_us = 1000;  // on-call alert threshold
    // Intake rate cap (auctions/second). 0 = push as fast as possible,
    // which floods the queues and measures burst queueing, not service
    // latency. A paced feed keeps queues shallow so latency reflects the
    // evaluate path.
    std::uint64_t intake_rate_per_second = 0;
};

struct EngineResult {
    std::uint64_t processed = 0;
    std::uint64_t bids = 0;
    std::uint64_t total_bid_cents = 0;
    double elapsed_seconds = 0.0;
    double auctions_per_second = 0.0;
};

class BidEngine {
public:
    BidEngine(std::vector<std::unique_ptr<Campaign>> campaigns, EngineConfig config);

    // Runs all requests through the engine and returns the outcome.
    // Deterministic in counts: every submitted request is processed
    // exactly once, so processed == requests.size(). Latency metrics are
    // available afterwards via metrics().
    EngineResult Run(const std::vector<AuctionRequest>& requests);

    const Metrics& metrics() const { return metrics_; }

private:
    void WorkerLoop(int worker_index);

    std::vector<std::unique_ptr<Campaign>> campaigns_;
    EngineConfig config_;
    std::vector<std::unique_ptr<RingBuffer<AuctionRequest, 4096>>> queues_;
    std::vector<std::thread> workers_;
    std::vector<std::atomic<std::uint64_t>> worker_bids_;
    std::vector<std::atomic<std::uint64_t>> worker_bid_cents_;
    std::atomic<bool> stop_{false};
    Metrics metrics_;
    std::atomic<std::uint64_t> processed_{0};
};

}  // namespace bid
