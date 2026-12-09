// Tests for the rider-driver matching module. No external framework:
// a small CHECK macro counts passes and failures, and main() returns
// non-zero when any test fails. Run with `make test`.
#include <chrono>
#include <cmath>
#include <iostream>
#include <string>
#include <vector>

#include "../src/matching.h"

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

// A scorer that always returns the same value, so scoring tests can
// isolate the weights from the model term.
class FixedScorer : public bid::ModelScorer {
public:
    explicit FixedScorer(double value) : value_(value) {}
    double Score(const bid::RiderRequest&, const bid::Driver&) const override {
        return value_;
    }

private:
    double value_;
};

bid::RiderRequest MakeRider(std::uint64_t id) {
    return bid::RiderRequest{id, /*pickup_zone=*/10, /*seats_needed=*/1,
                             /*max_eta_minutes=*/15.0, /*enqueued_ns=*/0};
}

bid::Driver MakeDriver(std::uint64_t id) {
    bid::Driver d;
    d.id = id;
    d.zone = 10;
    d.online = true;
    d.seats = 4;
    d.rating = 4.5;
    d.active_trips = 0;
    d.eta_minutes = 5.0;
    d.idle_minutes = 10.0;
    d.earnings_cents_today = 0;
    return d;
}

void TestEligibility() {
    using namespace bid;
    RiderRequest rider = MakeRider(1);
    Check(Eligible(rider, MakeDriver(1)), "online driver in zone with seats is eligible");

    Driver offline = MakeDriver(2);
    offline.online = false;
    Check(!Eligible(rider, offline), "offline driver is not eligible");

    Driver small = MakeDriver(3);
    small.seats = 0;
    Check(!Eligible(rider, small), "driver without a free seat is not eligible");

    Driver busy = MakeDriver(4);
    busy.active_trips = 3;
    Check(!Eligible(rider, busy), "driver at the active-trip cap is not eligible");

    Driver far_eta = MakeDriver(5);
    far_eta.eta_minutes = 15.1;
    Check(!Eligible(rider, far_eta), "driver past the rider max ETA is not eligible");

    Driver far_zone = MakeDriver(6);
    far_zone.zone = 13;
    Check(!Eligible(rider, far_zone), "driver three zones away is not eligible");

    Driver edge_zone = MakeDriver(7);
    edge_zone.zone = 12;
    Check(Eligible(rider, edge_zone), "driver two zones away is still eligible");

    RiderRequest big_party = MakeRider(2);
    big_party.seats_needed = 5;
    Check(!Eligible(big_party, MakeDriver(8)), "four-seat driver cannot take five riders");
}

void TestScoring() {
    using namespace bid;
    FixedScorer flat(5.0);
    RiderRequest rider = MakeRider(1);

    Driver near = MakeDriver(1);
    near.eta_minutes = 2.0;
    Driver far = MakeDriver(2);
    far.eta_minutes = 12.0;
    Check(ScoreMatch(rider, near, kControlWeights, flat) >
              ScoreMatch(rider, far, kControlWeights, flat),
          "nearer driver scores higher at equal rating and load");

    Driver top_rated = MakeDriver(3);
    top_rated.rating = 5.0;
    Driver low_rated = MakeDriver(4);
    low_rated.rating = 3.0;
    Check(ScoreMatch(rider, top_rated, kControlWeights, flat) >
              ScoreMatch(rider, low_rated, kControlWeights, flat),
          "higher-rated driver scores higher at equal ETA and load");

    Driver loaded = MakeDriver(5);
    loaded.active_trips = 2;
    Driver free = MakeDriver(6);
    free.active_trips = 0;
    Check(ScoreMatch(rider, free, kControlWeights, flat) >
              ScoreMatch(rider, loaded, kControlWeights, flat),
          "driver with no active trips scores higher than a loaded one");

    // Fairness: same ETA, rating, load — the driver idle longest wins,
    // and the challenger weights widen that gap.
    Driver idle_long = MakeDriver(7);
    idle_long.idle_minutes = 60.0;
    Driver idle_short = MakeDriver(8);
    idle_short.idle_minutes = 5.0;
    double control_gap = ScoreMatch(rider, idle_long, kControlWeights, flat) -
                         ScoreMatch(rider, idle_short, kControlWeights, flat);
    double challenger_gap = ScoreMatch(rider, idle_long, kChallengerWeights, flat) -
                            ScoreMatch(rider, idle_short, kChallengerWeights, flat);
    Check(control_gap > 0.0, "long-idle driver scores higher under control weights");
    Check(challenger_gap > control_gap,
          "challenger weights widen the fairness gap for long-idle drivers");
}

void TestModelHook() {
    using namespace bid;
    SeededStubScorer stub;
    RiderRequest rider = MakeRider(1);
    Driver d = MakeDriver(1);
    double first = stub.Score(rider, d);
    Check(first == stub.Score(rider, d), "stub scorer is deterministic for one pair");
    Check(first >= 0.0 && first <= 10.0, "stub scorer stays in the 0..10 range");

    // Swapping the scorer changes the winner: the model term is real.
    FixedScorer zero(0.0);
    FixedScorer ten(10.0);
    Driver a = MakeDriver(1);
    a.eta_minutes = 9.0;
    Driver b = MakeDriver(2);
    b.eta_minutes = 4.0;
    // With a zero model score the nearer driver wins; give the far driver
    // a model score of 10 and the near driver 0 by scoring per driver.
    class PerDriverScorer : public ModelScorer {
    public:
        double Score(const RiderRequest&, const Driver& driver) const override {
            return driver.id == 1 ? 10.0 : 0.0;
        }
    };
    PerDriverScorer per;
    double score_a = ScoreMatch(rider, a, kControlWeights, per);
    double score_b = ScoreMatch(rider, b, kControlWeights, per);
    Check(score_a > score_b,
          "model hook can lift a farther driver above a nearer one");
    (void)zero;
    (void)ten;
}

void TestBestMatch() {
    using namespace bid;
    SeededStubScorer stub;
    RiderRequest rider = MakeRider(1);

    std::vector<Driver> none;
    Check(!BestMatch(rider, none, stub).has_value(),
          "no drivers means no match");

    Driver offline = MakeDriver(1);
    offline.online = false;
    Check(!BestMatch(rider, {offline}, stub).has_value(),
          "no eligible drivers means no match");

    // Deterministic tie-break: identical drivers, lower id wins.
    FixedScorer flat(5.0);
    Driver first = MakeDriver(9);
    Driver second = MakeDriver(3);
    auto match = BestMatch(rider, {first, second}, flat);
    Check(match.has_value() && match->driver_id == 3,
          "tie between identical drivers breaks on the lower driver id");
    Check(match.has_value() && match->eligible_count == 2,
          "decision reports how many drivers were eligible");

    // The best match is the same every time for the same inputs.
    auto again = BestMatch(rider, {first, second}, flat);
    Check(again.has_value() && again->driver_id == match->driver_id &&
              again->score == match->score,
          "best match is deterministic across calls");

    // The variant follows the request id, not the driver set.
    auto m1 = BestMatch(MakeRider(7), {first, second}, flat);
    auto m2 = BestMatch(MakeRider(7), {second, first}, flat);
    Check(m1.has_value() && m2.has_value() && m1->variant == m2->variant,
          "experiment variant depends on the request id only");
}

void TestExperimentBuckets() {
    using namespace bid;
    int control = 0;
    int challenger = 0;
    for (std::uint64_t i = 0; i < 100; ++i) {
        int bucket = ExperimentBucket(i);
        Check(bucket == 0 || bucket == 1, "bucket is 0 or 1");
        if (bucket == 0) ++control;
        else ++challenger;
        Check(ExperimentBucket(i) == bucket, "same request id always lands in the same bucket");
    }
    Check(control > 0 && challenger > 0, "both experiment buckets get traffic");
}

// Timed, not asserted: how fast one match decision is on this machine.
void BenchmarkMatchDecisions() {
    using namespace bid;
    SeededStubScorer stub;
    std::vector<Driver> drivers;
    for (std::uint64_t i = 0; i < 50; ++i) {
        Driver d = MakeDriver(i);
        d.zone = 10 + static_cast<int>(i % 5);
        d.eta_minutes = 1.0 + static_cast<double>(i % 12);
        d.rating = 4.0 + static_cast<double>(i % 10) / 10.0;
        d.idle_minutes = static_cast<double>(i % 45);
        drivers.push_back(d);
    }
    constexpr int kDecisions = 10000;
    auto start = std::chrono::steady_clock::now();
    std::size_t matched = 0;
    for (int i = 0; i < kDecisions; ++i) {
        auto m = BestMatch(MakeRider(static_cast<std::uint64_t>(i)), drivers, stub);
        if (m.has_value()) ++matched;
    }
    auto elapsed = std::chrono::steady_clock::now() - start;
    double us_each = static_cast<double>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count()) /
        1000.0 / kDecisions;
    std::cout << "match benchmark: " << kDecisions << " decisions over 50 drivers, "
              << matched << " matched, " << us_each << " us per decision\n";
}

}  // namespace

int main() {
    TestEligibility();
    TestScoring();
    TestModelHook();
    TestBestMatch();
    TestExperimentBuckets();
    BenchmarkMatchDecisions();
    std::cout << g_passed << " passed, " << g_failed << " failed\n";
    return g_failed == 0 ? 0 : 1;
}
