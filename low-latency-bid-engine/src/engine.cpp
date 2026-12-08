// Bid engine implementation.
#include "engine.h"

#include <algorithm>
#include <chrono>
#include <limits>

namespace bid {

namespace {
std::uint64_t NowNs() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch())
            .count());
}
}  // namespace

BidEngine::BidEngine(std::vector<std::unique_ptr<Campaign>> campaigns,
                     EngineConfig config)
    : campaigns_(std::move(campaigns)),
      config_(config),
      metrics_(config.p99_budget_us) {
    if (config_.workers < 1) config_.workers = 1;
    for (int i = 0; i < config_.workers; ++i) {
        queues_.push_back(std::make_unique<RingBuffer<AuctionRequest, 4096>>());
    }
    worker_bids_ = std::vector<std::atomic<std::uint64_t>>(
        static_cast<std::size_t>(config_.workers));
    worker_bid_cents_ = std::vector<std::atomic<std::uint64_t>>(
        static_cast<std::size_t>(config_.workers));
}

EngineResult BidEngine::Run(const std::vector<AuctionRequest>& requests) {
    auto start = std::chrono::steady_clock::now();
    stop_.store(false, std::memory_order_relaxed);
    processed_.store(0, std::memory_order_relaxed);

    workers_.clear();
    for (int i = 0; i < config_.workers; ++i) {
        workers_.emplace_back([this, i] { WorkerLoop(i); });
    }

    // Intake: round-robin across worker queues, stamping enqueue time.
    // The ring buffer never blocks; a full queue is retried briefly.
    // When an intake rate is set, pushes are paced so the feed resembles
    // a live auction stream instead of an instant burst.
    std::size_t next_worker = 0;
    auto intake_start = std::chrono::steady_clock::now();
    std::chrono::nanoseconds pace_interval(0);
    if (config_.intake_rate_per_second > 0) {
        pace_interval = std::chrono::nanoseconds(
            1000000000ULL / config_.intake_rate_per_second);
    }
    std::size_t pushed = 0;
    for (const auto& req_in : requests) {
        if (pace_interval.count() > 0) {
            auto due = intake_start + pace_interval * pushed;
            std::this_thread::sleep_until(due);
        }
        AuctionRequest req = req_in;
        req.enqueued_ns = NowNs();
        auto& queue = *queues_[next_worker];
        next_worker = (next_worker + 1) % queues_.size();
        while (!queue.Push(req)) {
            std::this_thread::yield();  // back off, then retry
        }
        ++pushed;
    }

    // Wait until every request has been processed, then stop workers.
    while (processed_.load(std::memory_order_acquire) < requests.size()) {
        // Brief sleep, not a spin: on a small machine spinning workers
        // starve the intake thread and inflate queueing latency.
        std::this_thread::sleep_for(std::chrono::microseconds(100));
    }
    stop_.store(true, std::memory_order_release);
    for (auto& w : workers_) {
        if (w.joinable()) w.join();
    }

    auto end = std::chrono::steady_clock::now();
    double elapsed = std::chrono::duration<double>(end - start).count();

    EngineResult result;
    result.processed = metrics_.processed();
    result.bids = metrics_.bids();
    result.elapsed_seconds = elapsed;
    result.auctions_per_second =
        elapsed > 0 ? static_cast<double>(result.processed) / elapsed : 0.0;
    for (const auto& b : worker_bids_) (void)b;
    std::uint64_t cents = 0;
    for (const auto& c : worker_bid_cents_) cents += c.load();
    result.total_bid_cents = cents;
    return result;
}

void BidEngine::WorkerLoop(int worker_index) {
    auto& queue = *queues_[static_cast<std::size_t>(worker_index)];
    while (true) {
        AuctionRequest req;
        if (!queue.Pop(req)) {
            if (stop_.load(std::memory_order_acquire)) return;
            // Brief sleep, not a spin: idle workers must not starve the
            // intake thread on a small machine.
            std::this_thread::sleep_for(std::chrono::microseconds(20));
            continue;
        }
        // Highest bid across campaigns wins this auction's bid. Pricing
        // is pure; only the winner's price is reserved against budget.
        std::optional<Bid> best;
        NoBidReason last_reason = NoBidReason::kNone;
        for (const auto& campaign : campaigns_) {
            NoBidReason reason = NoBidReason::kNone;
            auto price = PriceFor(req, *campaign, &reason);
            if (price.has_value()) {
                if (!best.has_value() || *price > best->price_cents) {
                    best = Bid{campaign->id, *price};
                }
            } else if (reason != NoBidReason::kNone) {
                last_reason = reason;
            }
        }
        if (best.has_value()) {
            // Find the winning campaign and reserve; a failed reserve
            // (budget raced away) turns the bid into a budget no-bid.
            for (const auto& campaign : campaigns_) {
                if (campaign->id == best->campaign_id) {
                    if (!Reserve(*campaign, best->price_cents)) {
                        best.reset();
                        last_reason = NoBidReason::kBudgetExhausted;
                    }
                    break;
                }
            }
        } else if (campaigns_.empty()) {
            last_reason = NoBidReason::kNoTargeting;  // nothing to bid with
        }
        std::uint64_t done_ns = NowNs();
        std::uint64_t latency_us =
            (done_ns - req.enqueued_ns) / 1000;  // queue wait + evaluate time

        if (best.has_value()) {
            metrics_.RecordBid();
            worker_bids_[static_cast<std::size_t>(worker_index)].fetch_add(1);
            worker_bid_cents_[static_cast<std::size_t>(worker_index)].fetch_add(
                static_cast<std::uint64_t>(best->price_cents));
        } else {
            metrics_.RecordNoBid(last_reason);
        }
        metrics_.RecordLatencyUs(latency_us);
        metrics_.RecordProcessed();
        processed_.fetch_add(1, std::memory_order_release);
    }
}

}  // namespace bid
