// Tests for the low-latency bid engine. No external framework: a small
// CHECK macro counts passes and failures, and main() returns non-zero
// when any test fails. Run with `make test`.
#include <cmath>
#include <initializer_list>
#include <iostream>
#include <string>
#include <vector>

#include "../src/auction.h"
#include "../src/engine.h"
#include "../src/metrics.h"
#include "../src/ring_buffer.h"

namespace {

int g_passed = 0;
int g_failed = 0;

void Check(bool ok, const std::string& name) {
    if (ok) {
        ++g_passed;
    } else {
        ++g_failed;
        std::cout << "FAIL: " << name << "\n";
    }
}

std::unique_ptr<bid::Campaign> MakeCampaign(std::uint64_t id, std::int64_t base_bid,
                                            std::int64_t budget, double pacing,
                                            double quality,
                                            std::initializer_list<int> segments) {
    auto c = std::make_unique<bid::Campaign>();
    c->id = id;
    c->name = "c" + std::to_string(id);
    c->base_bid_cents = base_bid;
    c->daily_budget_cents = budget;
    c->pacing = pacing;
    c->quality = quality;
    for (int seg : segments) c->segment_mask |= (1u << seg);
    return c;
}

bid::AuctionRequest MakeRequest(std::uint64_t id, int segment, std::int64_t floor) {
    return bid::AuctionRequest{id, segment, floor, 0};
}

void TestPricing() {
    using namespace bid;
    auto c = MakeCampaign(1, 200, 100000, 1.0, 1.0, {3});
    auto price = PriceFor(MakeRequest(1, 3, 50), *c, nullptr);
    Check(price.has_value() && *price == 200, "full price when pacing and quality are 1");

    auto paced = MakeCampaign(2, 200, 100000, 0.5, 1.0, {3});
    price = PriceFor(MakeRequest(1, 3, 50), *paced, nullptr);
    Check(price.has_value() && *price == 100, "pacing 0.5 halves the bid");

    auto lowq = MakeCampaign(3, 200, 100000, 1.0, 0.5, {3});
    price = PriceFor(MakeRequest(1, 3, 50), *lowq, nullptr);
    Check(price.has_value() && *price == 100, "quality 0.5 halves the bid");

    auto both = MakeCampaign(4, 200, 100000, 0.5, 0.5, {3});
    price = PriceFor(MakeRequest(1, 3, 10), *both, nullptr);
    Check(price.has_value() && *price == 50, "pacing and quality multiply");

    auto capped = MakeCampaign(5, 200, 100000, 1.0, 1.0, {3});
    price = PriceFor(MakeRequest(1, 3, 50), *capped, nullptr);
    Check(price.has_value() && *price <= 200, "bid never exceeds the base bid");
}

void TestNoBidReasons() {
    using namespace bid;
    NoBidReason reason = NoBidReason::kNone;
    auto c = MakeCampaign(1, 200, 100000, 1.0, 1.0, {3});
    Check(!PriceFor(MakeRequest(1, 7, 50), *c, &reason).has_value() &&
              reason == NoBidReason::kNoTargeting,
          "no bid when the segment is not targeted");
    Check(!PriceFor(MakeRequest(1, 3, 250), *c, &reason).has_value() &&
              reason == NoBidReason::kBelowFloor,
          "no bid when the price is at or below the floor");
    auto broke = MakeCampaign(2, 200, 150, 1.0, 1.0, {3});
    Check(!PriceFor(MakeRequest(1, 3, 50), *broke, &reason).has_value() &&
              reason == NoBidReason::kBudgetExhausted,
          "no bid when the budget cannot cover the price");
    bid::Campaign empty;
    Check(!PriceFor(MakeRequest(1, 3, 50), empty, &reason).has_value(),
          "no bid from an empty campaign");
}

void TestReserve() {
    using namespace bid;
    auto c = MakeCampaign(1, 200, 500, 1.0, 1.0, {3});
    Check(Reserve(*c, 200), "reserve succeeds inside budget");
    Check(Reserve(*c, 200), "second reserve succeeds inside budget");
    Check(!Reserve(*c, 200), "reserve fails once the budget is exhausted");
    Check(c->spent_cents.load() == 400, "spend stops at the reserved amount");
    Check(c->spent_cents.load() <= c->daily_budget_cents,
          "spend never exceeds the budget");
}

void TestRingBuffer() {
    using namespace bid;
    RingBuffer<int, 8> buf;
    Check(buf.Empty(), "new ring buffer is empty");
    int out = 0;
    Check(!buf.Pop(out), "pop from an empty buffer fails");
    for (int i = 0; i < 8; ++i) Check(buf.Push(i), "push fills the buffer");
    Check(!buf.Push(99), "push to a full buffer fails");
    Check(buf.Size() == 8, "size reports a full buffer");
    for (int i = 0; i < 8; ++i) {
        Check(buf.Pop(out) && out == i, "pop returns items in FIFO order");
    }
    Check(buf.Empty(), "buffer is empty after draining");
    // Wrap-around: push/pop past the capacity boundary.
    for (int i = 0; i < 20; ++i) {
        Check(buf.Push(i), "push after wrap-around");
        Check(buf.Pop(out) && out == i, "pop after wrap-around keeps order");
    }
}

void TestMetrics() {
    using namespace bid;
    Metrics m(100);
    Check(m.p50_us() == 0 && m.p99_us() == 0, "percentiles are 0 with no samples");
    Check(!m.P99Alert(), "no alert with no samples");
    for (std::uint64_t v = 1; v <= 100; ++v) m.RecordLatencyUs(v);
    Check(m.Samples() == 100, "samples count matches recorded latencies");
    Check(m.p50_us() == 50, "p50 of 1..100 is 50");
    Check(m.p95_us() == 95, "p95 of 1..100 is 95");
    Check(m.p99_us() == 99, "p99 of 1..100 is 99");
    Check(!m.P99Alert(), "no alert when p99 is inside the budget");
    Metrics tight(10);
    for (std::uint64_t v = 1; v <= 100; ++v) tight.RecordLatencyUs(v);
    Check(tight.P99Alert(), "alert fires when p99 exceeds the budget");
    std::uint64_t buckets = 0;
    for (std::size_t i = 0; i <= kLatencyBucketsUs.size(); ++i) {
        buckets += m.BucketCount(i);
    }
    Check(buckets == 100, "histogram buckets add up to the sample count");
    m.RecordBid();
    m.RecordBid();
    m.RecordNoBid(NoBidReason::kNoTargeting);
    m.RecordNoBid(NoBidReason::kBudgetExhausted);
    m.RecordNoBid(NoBidReason::kBelowFloor);
    Check(m.bids() == 2, "bid counter counts bids");
    Check(m.no_bid_targeting() == 1 && m.no_bid_budget() == 1 &&
              m.no_bid_floor() == 1,
          "no-bid reasons are counted separately");
    std::string json = m.ToJson();
    Check(json.find("\"processed\":") != std::string::npos &&
              json.find("\"p99\":") != std::string::npos,
          "metrics JSON carries processed count and p99");
}

void TestEngine() {
    using namespace bid;
    auto build = [] {
        std::vector<std::unique_ptr<Campaign>> campaigns;
        auto c1 = std::make_unique<Campaign>();
        c1->id = 1;
        c1->name = "a";
        c1->base_bid_cents = 200;
        c1->daily_budget_cents = 100000000;
        c1->pacing = 1.0;
        c1->quality = 1.0;
        c1->segment_mask = (1u << 1) | (1u << 2);
        campaigns.push_back(std::move(c1));
        auto c2 = std::make_unique<Campaign>();
        c2->id = 2;
        c2->name = "b";
        c2->base_bid_cents = 300;
        c2->daily_budget_cents = 100000000;
        c2->pacing = 0.5;
        c2->quality = 1.0;
        c2->segment_mask = (1u << 2) | (1u << 3);
        campaigns.push_back(std::move(c2));
        return campaigns;
    };

    std::vector<AuctionRequest> requests;
    for (std::uint64_t i = 1; i <= 1000; ++i) {
        requests.push_back(MakeRequest(i, static_cast<int>(i % 4), 50));
    }
    EngineConfig config;
    config.workers = 4;
    config.p99_budget_us = 1000;
    BidEngine engine(build(), config);
    EngineResult r = engine.Run(requests);
    const Metrics& m = engine.metrics();
    Check(r.processed == 1000, "engine processes every submitted request exactly once");
    Check(m.processed() == 1000, "metrics processed count matches requests");
    Check(m.Samples() == 1000, "one latency sample per request");
    Check(m.bids() + m.no_bid_targeting() + m.no_bid_budget() + m.no_bid_floor() ==
              1000,
          "bids plus no-bid reasons add up to processed");
    Check(m.bids() > 0, "engine places bids on matching auctions");
    Check(m.no_bid_targeting() > 0, "segment 0 auctions produce targeting no-bids");
    Check(r.total_bid_cents > 0, "total bid value is positive");
    Check(r.auctions_per_second > 0, "throughput is reported");

    // One worker gives the same counts as four: counts are deterministic.
    BidEngine single(build(), EngineConfig{1, 1000});
    EngineResult r1 = single.Run(requests);
    Check(r1.processed == r.processed && r1.bids == r.bids,
          "one worker and four workers agree on counts");

    // Empty input is a clean no-op.
    BidEngine empty(build(), config);
    EngineResult re = empty.Run({});
    Check(re.processed == 0 && re.bids == 0, "empty input processes nothing");

    // No campaigns: every auction is a targeting no-bid.
    BidEngine nocamp(std::vector<std::unique_ptr<Campaign>>{}, config);
    EngineResult rn = nocamp.Run(requests);
    Check(rn.processed == 1000 && rn.bids == 0 &&
              nocamp.metrics().no_bid_targeting() == 1000,
          "no campaigns means no bids");

    // Budget is never exceeded even under contention.
    std::vector<std::unique_ptr<Campaign>> small;
    auto sc = std::make_unique<Campaign>();
    sc->id = 9;
    sc->name = "small";
    sc->base_bid_cents = 100;
    sc->daily_budget_cents = 5000;
    sc->pacing = 1.0;
    sc->quality = 1.0;
    sc->segment_mask = (1u << 1);
    Campaign* raw = sc.get();
    small.push_back(std::move(sc));
    std::vector<AuctionRequest> many;
    for (std::uint64_t i = 1; i <= 5000; ++i) many.push_back(MakeRequest(i, 1, 10));
    BidEngine contended(std::move(small), config);
    EngineResult rc = contended.Run(many);
    Check(raw->spent_cents.load() <= 5000,
          "campaign spend never exceeds budget under contention");
    Check(rc.bids == 50, "exactly 50 bids of 100 cents fit a 5000-cent budget");
}

}  // namespace

int main() {
    TestPricing();
    TestNoBidReasons();
    TestReserve();
    TestRingBuffer();
    TestMetrics();
    TestEngine();
    std::cout << g_passed << " passed, " << g_failed << " failed\n";
    return g_failed == 0 ? 0 : 1;
}
