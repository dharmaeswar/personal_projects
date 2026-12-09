// Rider-driver matching: the decision at the heart of a real-time
// marketplace. Added Dec 9, 2026 as the role project update for Uber
// Software Engineer II, Matching Platform (Job 304215).
//
// The JD asks for a low-latency platform making millions of real-time
// match decisions per second, modular systems that let new products ship
// without rework, and an ML platform for matching (real-time inference,
// model deployment, experimentation). This module models exactly that,
// on top of the engine's existing lock-free ring buffer and latency
// metrics: a pure eligibility check, a weighted score, a pluggable
// model-scoring interface (the real-time inference hook — a deployed
// model slots in without touching the engine), and deterministic A/B
// experiment variants for the scoring weights.
//
// All data is synthetic and seeded. Nothing here talks to a real
// rideshare system, real riders, or real drivers.
#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace bid {

// One rider waiting for a driver.
struct RiderRequest {
    std::uint64_t id = 0;
    int pickup_zone = 0;            // coarse zone-grid id
    int seats_needed = 1;
    double max_eta_minutes = 15.0;  // rider will not wait longer than this
    std::uint64_t enqueued_ns = 0;  // steady-clock time the request entered the queue
};

// One driver who could take the ride.
struct Driver {
    std::uint64_t id = 0;
    int zone = 0;                   // coarse zone-grid id
    bool online = true;
    int seats = 4;
    double rating = 5.0;            // 0..5
    int active_trips = 0;           // load right now
    double eta_minutes = 0.0;       // drive time to the rider
    double idle_minutes = 0.0;      // time since the last trip ended (fairness signal)
    std::int64_t earnings_cents_today = 0;
};

// Weights for the match score. Higher score wins. Two variants ship so
// scoring changes can be experimented on instead of flipped globally.
struct MatchWeights {
    double eta = 1.0;       // one minute of ETA costs one point
    double rating = 2.0;    // one rating star is worth two points
    double load = 3.0;      // each active trip costs three points
    double fairness = 0.05; // one idle minute is worth 0.05 points
    double model = 1.0;     // weight on the ML model score (0..10 scale)
};

// Control: fairness is a small tie-breaker. Challenger: idle time counts
// three times as much, spreading work to drivers waiting longest.
inline const MatchWeights kControlWeights{1.0, 2.0, 3.0, 0.05, 1.0};
inline const MatchWeights kChallengerWeights{1.0, 2.0, 3.0, 0.15, 1.0};

// The real-time inference hook. A deployed matching model implements
// this interface; the engine never sees model internals, so a new model
// version deploys by swapping the scorer, not by rewriting the engine.
class ModelScorer {
public:
    virtual ~ModelScorer() = default;
    // 0..10, higher = better match. Must be deterministic for a given
    // (rider, driver) pair so decisions are reproducible.
    virtual double Score(const RiderRequest& rider, const Driver& driver) const = 0;
};

// Deterministic stand-in for a deployed model: a seeded hash of the
// (rider id, driver id) pair, so runs are reproducible with no model
// server. Scores 0..10.
class SeededStubScorer : public ModelScorer {
public:
    double Score(const RiderRequest& rider, const Driver& driver) const override;
};

// Eligibility is a pure function, so the rule set can be tested and
// changed without touching scoring or the engine.
bool Eligible(const RiderRequest& rider, const Driver& driver);

// Weighted match score. Higher is better. Deterministic for a given
// (rider, driver, weights, scorer).
double ScoreMatch(const RiderRequest& rider, const Driver& driver,
                  const MatchWeights& weights, const ModelScorer& scorer);

// Deterministic experiment bucket: 0 = control weights, 1 = challenger
// weights. Same request id always lands in the same bucket.
int ExperimentBucket(std::uint64_t request_id);

struct MatchDecision {
    std::uint64_t driver_id = 0;
    double score = 0.0;
    int variant = 0;              // 0 = control, 1 = challenger
    std::size_t eligible_count = 0;
};

// Best eligible driver for the rider, or nullopt when nobody is
// eligible. Ties break on the lower driver id, so the decision is
// fully deterministic. The variant is picked from the request id, so
// an experiment runs without any per-request configuration.
std::optional<MatchDecision> BestMatch(const RiderRequest& rider,
                                       const std::vector<Driver>& drivers,
                                       const ModelScorer& scorer);

}  // namespace bid
