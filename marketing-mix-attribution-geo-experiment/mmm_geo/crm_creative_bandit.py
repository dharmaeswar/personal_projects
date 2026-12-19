"""CRM creative-optimization bandit + offline evaluation (added Dec 19, 2026).

Built for Uber's Sr Applied Scientist, Marketing Applied Science posting
(req 306174): marketing-communications optimization, content-user matching,
timing and personalization, decisioning with bandits, and evaluation
frameworks for LLM-generated creative.

All data is synthetic and seeded. Four user segments each respond best to a
different creative variant (a planted segment x creative conversion matrix),
and each segment has a planted best send-time slot. A per-segment
Thompson-sampling (Beta-Bernoulli) bandit learns which creative to send to
whom; it is benchmarked against a uniform-random policy and a single
global-best-creative policy, with regret measured against the per-segment
oracle. Logged decisions carry propensities so a target policy can be scored
offline with inverse-propensity (IPS) and self-normalised IPS estimators
before any online experiment. A rule-based guardrail gate screens
LLM-style generated copy (grounded claims only, personalisation token,
length, banned pressure phrases) before it may enter the bandit arm set.

This is a methods demo on synthetic data: no real Uber, CRM or user data,
no production bandit/RL system, and no claim of marketing-optimization
experience at scale. The copy gate is deterministic rules, not an LLM judge.
"""
from __future__ import annotations

import re

import numpy as np

SEGMENTS = ["new", "active", "lapsed", "high_value"]
CREATIVES = ["discount", "social_proof", "urgency", "personalized_content"]
SLOTS = ["morning", "midday", "evening"]

# Planted truth: P(convert | segment, creative) at the segment's best slot.
# Each segment has a different winner, so one global creative cannot be optimal.
TRUE_RATES = {
    "new":        {"discount": 0.10, "social_proof": 0.06, "urgency": 0.04, "personalized_content": 0.07},
    "active":     {"discount": 0.05, "social_proof": 0.07, "urgency": 0.06, "personalized_content": 0.11},
    "lapsed":     {"discount": 0.12, "social_proof": 0.05, "urgency": 0.08, "personalized_content": 0.06},
    "high_value": {"discount": 0.04, "social_proof": 0.10, "urgency": 0.05, "personalized_content": 0.09},
}
BEST_SLOT = {"new": "evening", "active": "morning",
             "lapsed": "midday", "high_value": "evening"}
OFF_SLOT_PENALTY = 0.6  # sending off the best slot scales conversion by this


def true_rate(segment: str, creative: str, slot: str | None = None) -> float:
    rate = TRUE_RATES[segment][creative]
    if slot is not None and slot != BEST_SLOT[segment]:
        rate *= OFF_SLOT_PENALTY
    return rate


def oracle_creative(segment: str) -> str:
    return max(CREATIVES, key=lambda c: TRUE_RATES[segment][c])


class SegmentBandit:
    """Thompson sampling with an independent Beta posterior per segment x creative."""

    def __init__(self, prior: tuple[float, float] = (1.0, 1.0), seed: int = 42):
        self.alpha = {s: {c: prior[0] for c in CREATIVES} for s in SEGMENTS}
        self.beta = {s: {c: prior[1] for c in CREATIVES} for s in SEGMENTS}
        self.pulls = {s: {c: 0 for c in CREATIVES} for s in SEGMENTS}
        self.rng = np.random.default_rng(seed)

    def choose(self, segment: str) -> str:
        draws = {c: self.rng.beta(self.alpha[segment][c], self.beta[segment][c])
                 for c in CREATIVES}
        return max(draws, key=draws.get)

    def posterior_mean(self, segment: str, creative: str) -> float:
        a, b = self.alpha[segment][creative], self.beta[segment][creative]
        return a / (a + b)

    def update(self, segment: str, creative: str, reward: int) -> None:
        if reward:
            self.alpha[segment][creative] += 1
        else:
            self.beta[segment][creative] += 1
        self.pulls[segment][creative] += 1

    def best_creative(self, segment: str) -> str:
        return max(CREATIVES, key=lambda c: self.posterior_mean(segment, c))


def simulate(policy: str, n: int = 20000, seed: int = 42) -> dict:
    """Run one policy over n seeded CRM sends; report reward and oracle regret.

    Policies: 'thompson' (per-segment bandit), 'uniform' (random creative),
    'global_best' (the single creative with the best average true rate,
    sent to everyone). All policies send at each segment's best slot, so the
    comparison isolates creative-to-user matching. Every decision is logged
    with its propensity under the logging policy (uniform logging only has a
    known closed-form propensity; for thompson the logged propensity is the
    Monte-Carlo posterior win rate at decision time, approximated crudely and
    flagged as such -- offline IPS below uses uniform logs).
    """
    rng = np.random.default_rng(seed)
    bandit = SegmentBandit(seed=seed + 1)
    global_creative = max(
        CREATIVES,
        key=lambda c: np.mean([TRUE_RATES[s][c] for s in SEGMENTS]))
    segments = rng.choice(SEGMENTS, size=n)
    log, rewards, regret = [], 0, 0.0
    for segment in segments:
        if policy == "thompson":
            creative, propensity = bandit.choose(segment), None
        elif policy == "uniform":
            creative = str(rng.choice(CREATIVES))
            propensity = 1.0 / len(CREATIVES)
        elif policy == "global_best":
            creative, propensity = global_creative, 1.0
        else:
            raise ValueError(f"unknown policy {policy!r}")
        rate = true_rate(segment, creative, BEST_SLOT[segment])
        reward = int(rng.random() < rate)
        rewards += reward
        regret += true_rate(segment, oracle_creative(segment)) - rate
        log.append({"segment": str(segment), "creative": creative,
                    "reward": reward, "propensity": propensity})
        if policy == "thompson":
            bandit.update(segment, creative, reward)
    out = {"policy": policy, "n": n, "conversions": rewards,
           "conversion_rate": rewards / n, "cumulative_regret": regret,
           "regret_per_send": regret / n, "log": log}
    if policy == "thompson":
        out["learned_best"] = {s: bandit.best_creative(s) for s in SEGMENTS}
        out["posterior_means"] = {
            s: {c: bandit.posterior_mean(s, c) for c in CREATIVES}
            for s in SEGMENTS}
    return out


def ips_estimate(log: list[dict], target: dict[str, str],
                 clip: float = 10.0) -> dict:
    """Offline value of a deterministic target policy from logged bandit data.

    target maps segment -> creative. IPS reweights logged rewards by
    1/propensity where the logged action matches the target; SNIPS
    self-normalises the weights. Weights are clipped for variance control.
    Only rows with a known propensity are used.
    """
    rows = [r for r in log if r.get("propensity")]
    if not rows:
        raise ValueError("log has no rows with known propensities")
    weights, weighted_rewards = [], []
    for r in rows:
        match = 1.0 if target[r["segment"]] == r["creative"] else 0.0
        w = min(match / r["propensity"], clip)
        weights.append(w)
        weighted_rewards.append(w * r["reward"])
    weights = np.array(weights)
    weighted_rewards = np.array(weighted_rewards)
    return {"n_logged": len(rows),
            "ips": float(weighted_rewards.mean()),
            "snips": float(weighted_rewards.sum() / weights.sum())
            if weights.sum() else 0.0,
            "effective_sample_size": float(weights.sum() ** 2
                                           / (weights ** 2).sum())
            if (weights ** 2).sum() else 0.0}


def timing_lift(n: int = 20000, seed: int = 42) -> dict:
    """Planted send-time effect: best slot vs a random slot, oracle creative."""
    rng = np.random.default_rng(seed)
    segments = rng.choice(SEGMENTS, size=n)
    best = np.array([true_rate(s, oracle_creative(s), BEST_SLOT[s])
                     for s in segments])
    random_slot = np.array([
        true_rate(s, oracle_creative(s), str(rng.choice(SLOTS)))
        for s in segments])
    return {"best_slot_rate": float(best.mean()),
            "random_slot_rate": float(random_slot.mean()),
            "relative_lift": float(best.mean() / random_slot.mean() - 1)}


BANNED_PHRASES = ["act now or lose", "guaranteed", "you won", "free money",
                  "last chance!!!"]


def screen_generated_copy(copy: str, allowed_discount_pct: float | None,
                          max_chars: int = 140) -> dict:
    """Guardrail gate for LLM-style generated CRM copy before it becomes an arm.

    Checks: length, a personalisation token ({name} or {city}), no banned
    pressure phrases, and claim grounding -- any percentage in the copy must
    match an approved discount, so an invented '50% off' is rejected.
    Deterministic rules, deliberately not an LLM judge.
    """
    problems = []
    if len(copy) > max_chars:
        problems.append(f"too long: {len(copy)} chars > {max_chars}")
    if "{name}" not in copy and "{city}" not in copy:
        problems.append("missing personalisation token {name}/{city}")
    lowered = copy.lower()
    for phrase in BANNED_PHRASES:
        if phrase in lowered:
            problems.append(f"banned phrase: {phrase!r}")
    for pct in re.findall(r"(\d+(?:\.\d+)?)\s*%", copy):
        if allowed_discount_pct is None or float(pct) != allowed_discount_pct:
            problems.append(f"ungrounded claim: {pct}% not an approved offer")
    return {"approved": not problems, "problems": problems}


def crm_creative_report(n: int = 20000, seed: int = 42) -> dict:
    """One-call report: bandit vs baselines, offline IPS, timing, copy gate."""
    thompson = simulate("thompson", n=n, seed=seed)
    uniform = simulate("uniform", n=n, seed=seed)
    global_best = simulate("global_best", n=n, seed=seed)
    oracle_policy = {s: oracle_creative(s) for s in SEGMENTS}
    offline = ips_estimate(uniform["log"], oracle_policy)
    true_oracle_value = float(np.mean(
        [TRUE_RATES[s][oracle_creative(s)] for s in SEGMENTS]))
    copies = [
        ("Hi {name}, your usual ride in {city} is 20% off this weekend.", 20.0),
        ("Hi {name}, 50% off everything, guaranteed lowest price!", 20.0),
        ("Book now, act now or lose your discount forever!!!", None),
    ]
    return {
        "thompson": {k: thompson[k] for k in
                     ("conversion_rate", "cumulative_regret", "learned_best")},
        "uniform": {k: uniform[k] for k in
                    ("conversion_rate", "cumulative_regret")},
        "global_best": {k: global_best[k] for k in
                        ("conversion_rate", "cumulative_regret")},
        "oracle_policy": oracle_policy,
        "offline_ips_oracle": offline,
        "true_oracle_value": true_oracle_value,
        "timing": timing_lift(n=n, seed=seed),
        "copy_gate": [screen_generated_copy(c, d) for c, d in copies],
        "note": "Synthetic seeded demo; no real CRM/user data or production "
                "bandit system is claimed.",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(crm_creative_report(), indent=2))
