// Demo: run 100,000 synthetic auctions through the bid engine and print
// throughput, latency percentiles and the no-bid breakdown. All data is
// generated in-process from a fixed seed, so the run is reproducible.
#include <chrono>
#include <fstream>
#include <iostream>
#include <random>

#include "engine.h"

int main() {
    using namespace bid;

    std::mt19937_64 rng(7);  // fixed seed: same run every time
    std::uniform_int_distribution<int> segment_dist(0, 9);
    std::uniform_int_distribution<std::int64_t> floor_dist(10, 100);
    std::uniform_int_distribution<std::int64_t> base_bid_dist(50, 500);
    std::uniform_int_distribution<std::int64_t> budget_dist(1000000, 5000000);
    std::uniform_real_distribution<double> factor_dist(0.5, 1.0);

    constexpr int kCampaigns = 100;
    constexpr int kAuctions = 100000;

    std::vector<std::unique_ptr<Campaign>> campaigns;
    for (int i = 0; i < kCampaigns; ++i) {
        auto c = std::make_unique<Campaign>();
        c->id = static_cast<std::uint64_t>(i + 1);
        c->name = "campaign-" + std::to_string(i + 1);
        c->base_bid_cents = base_bid_dist(rng);
        c->daily_budget_cents = budget_dist(rng);
        c->pacing = factor_dist(rng);
        c->quality = factor_dist(rng);
        // Each campaign targets 3 of the 10 segments.
        for (int s = 0; s < 3; ++s) {
            c->segment_mask |= (1u << segment_dist(rng));
        }
        campaigns.push_back(std::move(c));
    }

    std::vector<AuctionRequest> requests;
    requests.reserve(kAuctions);
    for (int i = 0; i < kAuctions; ++i) {
        requests.push_back(AuctionRequest{static_cast<std::uint64_t>(i + 1),
                                          segment_dist(rng), floor_dist(rng), 0});
    }

    EngineConfig config;
    config.workers = 4;
    config.p99_budget_us = 1000;
    // Paced live-style feed: 50,000 auctions/second across 4 workers.
    // Kept well under the engine's clean-machine capacity so the measured
    // latency reflects the evaluate path, not queueing under a burst.
    config.intake_rate_per_second = 50000;

    // Service benchmark: the evaluate path on one thread, no queues and
    // no sleeps. This is the stable number — end-to-end latency on this
    // shared machine is dominated by thread scheduling, not by the
    // evaluate path, so it is reported separately below.
    {
        auto t0 = std::chrono::steady_clock::now();
        std::uint64_t bench_bids = 0;
        for (const auto& req : requests) {
            std::optional<std::int64_t> best;
            for (const auto& c : campaigns) {
                auto price = PriceFor(req, *c, nullptr);
                if (price.has_value() &&
                    (!best.has_value() || *price > *best)) {
                    best = price;
                }
            }
            if (best.has_value()) ++bench_bids;
        }
        auto t1 = std::chrono::steady_clock::now();
        double secs = std::chrono::duration<double>(t1 - t0).count();
        std::cout << "service benchmark: " << bench_bids << " bids from "
                  << requests.size() << " auctions x " << campaigns.size()
                  << " campaigns in " << secs << "s ("
                  << (secs * 1e6 / static_cast<double>(requests.size()))
                  << "us per auction, single thread)\n";
    }

    BidEngine engine(std::move(campaigns), config);
    EngineResult result = engine.Run(requests);
    const Metrics& m = engine.metrics();

    std::cout << "auctions: " << result.processed << "\n";
    std::cout << "bids: " << result.bids << " ("
              << (result.processed > 0
                      ? 100.0 * static_cast<double>(result.bids) /
                            static_cast<double>(result.processed)
                      : 0.0)
              << "%)\n";
    std::cout << "no-bid targeting: " << m.no_bid_targeting() << "\n";
    std::cout << "no-bid budget: " << m.no_bid_budget() << "\n";
    std::cout << "no-bid floor: " << m.no_bid_floor() << "\n";
    std::cout << "total bid value (cents): " << result.total_bid_cents << "\n";
    std::cout << "elapsed (s): " << result.elapsed_seconds << "\n";
    std::cout << "throughput (auctions/s): "
              << static_cast<std::uint64_t>(result.auctions_per_second) << "\n";
    std::cout << "latency p50 (us): " << m.p50_us() << "\n";
    std::cout << "latency p95 (us): " << m.p95_us() << "\n";
    std::cout << "latency p99 (us): " << m.p99_us() << "\n";
    std::cout << "p99 alert (budget 1000us): " << (m.P99Alert() ? "YES" : "no") << "\n";
    std::cout << "metrics: " << m.ToJson() << "\n";

    std::ofstream out("metrics.json");
    out << m.ToJson() << "\n";
    return 0;
}
