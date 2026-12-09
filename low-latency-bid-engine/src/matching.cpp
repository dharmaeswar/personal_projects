// Rider-driver matching: eligibility, weighted scoring, the ML model
// hook, and deterministic experiment variants. See matching.h.
#include "matching.h"

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace bid {

namespace {
// A driver more than this many zones away is not a realistic pickup.
constexpr int kMaxZoneDistance = 2;
// A driver already carrying this many trips takes no more.
constexpr int kMaxActiveTrips = 3;

// SplitMix64-style mix: deterministic, well spread, no state.
std::uint64_t Mix64(std::uint64_t x) {
    x += 0x9e3779b97f4a7c15ull;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ull;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebull;
    return x ^ (x >> 31);
}
}  // namespace

double SeededStubScorer::Score(const RiderRequest& rider, const Driver& driver) const {
    std::uint64_t mixed = Mix64(rider.id * 0x9e3779b97f4a7c15ull ^ driver.id);
    // 0..10 in 0.01 steps.
    return static_cast<double>(mixed % 1001) / 100.0;
}

bool Eligible(const RiderRequest& rider, const Driver& driver) {
    if (!driver.online) return false;
    if (driver.seats < rider.seats_needed) return false;
    if (driver.active_trips >= kMaxActiveTrips) return false;
    if (driver.eta_minutes > rider.max_eta_minutes) return false;
    int zone_distance = std::abs(driver.zone - rider.pickup_zone);
    if (zone_distance > kMaxZoneDistance) return false;
    return true;
}

double ScoreMatch(const RiderRequest& rider, const Driver& driver,
                  const MatchWeights& weights, const ModelScorer& scorer) {
    (void)rider;  // the stub scorer uses the rider id; the weights do not
    return -driver.eta_minutes * weights.eta + driver.rating * weights.rating -
           static_cast<double>(driver.active_trips) * weights.load +
           driver.idle_minutes * weights.fairness +
           scorer.Score(rider, driver) * weights.model;
}

int ExperimentBucket(std::uint64_t request_id) {
    return static_cast<int>(Mix64(request_id) & 1ull);
}

std::optional<MatchDecision> BestMatch(const RiderRequest& rider,
                                       const std::vector<Driver>& drivers,
                                       const ModelScorer& scorer) {
    int variant = ExperimentBucket(rider.id);
    const MatchWeights& weights = variant == 0 ? kControlWeights : kChallengerWeights;
    std::optional<MatchDecision> best;
    std::size_t eligible = 0;
    for (const Driver& driver : drivers) {
        if (!Eligible(rider, driver)) continue;
        ++eligible;
        double score = ScoreMatch(rider, driver, weights, scorer);
        if (!best.has_value() || score > best->score ||
            (score == best->score && driver.id < best->driver_id)) {
            best = MatchDecision{driver.id, score, variant, 0};
        }
    }
    if (best.has_value()) best->eligible_count = eligible;
    return best;
}

}  // namespace bid
