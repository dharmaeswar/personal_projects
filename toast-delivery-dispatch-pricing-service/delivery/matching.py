"""Real-time matching platform: low-latency rider-driver match decisions.

This module models the core of Uber's Matching Platform work for the
Software Engineer II, Matching Platform application (job 304215): a
highly scalable, low-latency platform powering millions of real-time
match decisions per second, optimizing for fairness, efficiency and
marketplace health.

Design, mirroring the JD:

- **Low-latency decisions** — each candidate evaluation has a modeled
  cost; the matcher stops when the per-decision latency budget is spent
  and reports ``truncated`` honestly instead of silently returning a
  partial result as if it were complete.
- **Fairness + efficiency** — the score blends ETA, driver rating, current
  load, and idle time (longest-idle drivers get a fairness boost), plus
  an ML suitability score when the matching model supplies one.
- **Marketplace health** — match rate, average ETA, unassigned requests
  and per-zone supply/demand are reported so a bottleneck is visible.
- **Experimentation** — two scoring policies (latency-first vs
  fairness-first) can be compared on the same request batch, the way an
  ML-powered matching experiment would be run.

All data is synthetic and seeded. Nothing here models a real Uber system,
real riders, or real drivers; ETAs are estimates from distance and load.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

# Modeled cost of scoring one candidate, in milliseconds. The matcher
# enforces the latency budget against this model, not wall-clock time,
# so results are deterministic and testable.
EVAL_COST_MS = 0.05
DEFAULT_LATENCY_BUDGET_MS = 5.0


@dataclass
class Candidate:
    driver_id: str
    zone: str
    eta_min: float
    idle_min: float
    rating: float  # 0.0 - 5.0
    active_matches: int = 0
    online: bool = True
    ml_score: float | None = None  # model suitability, 0.0 - 1.0

    def is_eligible(self) -> bool:
        return (self.online and self.eta_min >= 0 and self.idle_min >= 0
                and 0.0 <= self.rating <= 5.0
                and (self.ml_score is None
                     or 0.0 <= self.ml_score <= 1.0))

    def score(self, weights: dict) -> float:
        """Lower is better. ETA and load push the score up; idle time,
        rating and the ML score pull it down."""
        s = (weights.get("eta", 2.0) * self.eta_min
             + weights.get("load", 8.0) * self.active_matches
             - weights.get("idle", 0.15) * min(self.idle_min, 60)
             - weights.get("rating", 4.0) * self.rating)
        if self.ml_score is not None:
            s -= weights.get("ml", 10.0) * self.ml_score
        return s


@dataclass
class MatchDecision:
    request_id: str
    driver_id: str | None
    score: float | None
    evaluated: int
    latency_ms: float
    truncated: bool
    reason: str


LATENCY_FIRST = {"eta": 3.0, "load": 8.0, "idle": 0.05, "rating": 2.0, "ml": 10.0}
FAIRNESS_FIRST = {"eta": 1.5, "load": 12.0, "idle": 0.5, "rating": 4.0, "ml": 10.0}


def match_one(request_id: str, zone: str, candidates: list,
              weights: dict | None = None,
              latency_budget_ms: float = DEFAULT_LATENCY_BUDGET_MS) -> MatchDecision:
    """Pick the best eligible candidate in the zone, within the budget."""
    weights = weights or LATENCY_FIRST
    best = None
    best_score = None
    evaluated = 0
    spent_ms = 0.0
    truncated = False
    for cand in candidates:
        if cand.zone != zone or not cand.is_eligible():
            continue
        if spent_ms + EVAL_COST_MS > latency_budget_ms:
            truncated = True
            break
        spent_ms += EVAL_COST_MS
        evaluated += 1
        s = cand.score(weights)
        if best_score is None or (s, cand.driver_id) < (best_score, best.driver_id):
            best, best_score = cand, s
    if best is None:
        return MatchDecision(request_id, None, None, evaluated, spent_ms,
                             truncated, "no eligible candidate in zone")
    return MatchDecision(request_id, best.driver_id, round(best_score, 3),
                         evaluated, spent_ms, truncated, "matched")


@dataclass
class MarketplaceHealth:
    requests: int
    matched: int
    avg_eta_min: float | None
    unassigned: int
    matches_per_driver: dict = field(default_factory=dict)
    zone_demand: dict = field(default_factory=dict)
    zone_supply: dict = field(default_factory=dict)

    @property
    def match_rate(self) -> float:
        return self.matched / self.requests if self.requests else 0.0

    @property
    def fairness_spread(self) -> int:
        """Max minus min matches across drivers that got at least one
        match — 0 means perfectly even distribution."""
        if not self.matches_per_driver:
            return 0
        values = list(self.matches_per_driver.values())
        return max(values) - min(values)

    def bottleneck_zones(self) -> list:
        """Zones where demand exceeds supply."""
        return [z for z, d in self.zone_demand.items()
                if d > self.zone_supply.get(z, 0)]


def run_batch(requests: list, candidates: list,
              weights: dict | None = None,
              latency_budget_ms: float = DEFAULT_LATENCY_BUDGET_MS) -> tuple:
    """Match a batch of requests; return (decisions, health).

    ``requests`` is a list of (request_id, zone). Candidates are shared
    across the batch and their ``active_matches`` counts update as they
    are matched, so later decisions see the load earlier ones created.
    """
    decisions = []
    matched_etas = []
    per_driver: dict = {}
    zone_demand: dict = {}
    zone_supply: dict = {}
    for zone in {c.zone for c in candidates}:
        zone_supply[zone] = sum(1 for c in candidates
                                if c.zone == zone and c.online)
    for request_id, zone in requests:
        zone_demand[zone] = zone_demand.get(zone, 0) + 1
        decision = match_one(request_id, zone, candidates, weights,
                             latency_budget_ms)
        decisions.append(decision)
        if decision.driver_id is not None:
            per_driver[decision.driver_id] = \
                per_driver.get(decision.driver_id, 0) + 1
            chosen = next(c for c in candidates
                          if c.driver_id == decision.driver_id)
            matched_etas.append(chosen.eta_min)
            chosen.active_matches += 1
    health = MarketplaceHealth(
        requests=len(requests),
        matched=sum(1 for d in decisions if d.driver_id is not None),
        avg_eta_min=(round(sum(matched_etas) / len(matched_etas), 2)
                     if matched_etas else None),
        unassigned=sum(1 for d in decisions if d.driver_id is None),
        matches_per_driver=per_driver,
        zone_demand=zone_demand, zone_supply=zone_supply)
    return decisions, health


def compare_policies(requests: list, candidates: list,
                     latency_budget_ms: float = DEFAULT_LATENCY_BUDGET_MS) -> dict:
    """Run the same batch under both scoring policies and compare."""
    import copy
    out = {}
    for name, weights in (("latency_first", LATENCY_FIRST),
                          ("fairness_first", FAIRNESS_FIRST)):
        _, health = run_batch(requests, copy.deepcopy(candidates), weights,
                              latency_budget_ms)
        out[name] = {"match_rate": round(health.match_rate, 3),
                     "avg_eta_min": health.avg_eta_min,
                     "fairness_spread": health.fairness_spread,
                     "unassigned": health.unassigned}
    return out
