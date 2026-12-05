"""Pilot releases and A/B experiments for new promotion ideas.

A new promotion feature (a new offer type, a new discount rule) does not
go to every seller at once. It rolls out to a pilot percentage of sellers,
split deterministically into control and treatment by hashing the seller
id, so the same seller always lands in the same arm. The experiment
summary reports conversion per arm, lift, a two-proportion z-score, and a
sample-ratio-mismatch (SRM) check on the observed split — the same checks
a team uses to decide whether a pilot result can be trusted.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone


def _bucket(seller_id: str, experiment_id: str) -> int:
    """Deterministic 0-99 bucket for one seller in one experiment."""
    digest = hashlib.sha256(f"{experiment_id}:{seller_id}".encode()).hexdigest()
    return int(digest[:8], 16) % 100


def assign_variant(seller_id: str, experiment_id: str, rollout_pct: int) -> str:
    """Return 'control', 'treatment', or 'not_enrolled'."""
    if not 0 <= rollout_pct <= 100:
        raise ValueError("rollout_pct must be between 0 and 100")
    bucket = _bucket(seller_id, experiment_id)
    if bucket >= rollout_pct:
        return "not_enrolled"
    return "control" if bucket < rollout_pct // 2 else "treatment"


@dataclass
class Experiment:
    id: str
    name: str
    rollout_pct: int
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    exposures: dict[str, int] = field(default_factory=lambda: {"control": 0, "treatment": 0})
    conversions: dict[str, int] = field(default_factory=lambda: {"control": 0, "treatment": 0})

    def record_exposure(self, variant: str) -> None:
        if variant in self.exposures:
            self.exposures[variant] += 1

    def record_conversion(self, variant: str) -> None:
        if variant in self.conversions:
            self.conversions[variant] += 1


def _z_two_proportions(n_a: int, x_a: int, n_b: int, x_b: int) -> float:
    if n_a == 0 or n_b == 0:
        return 0.0
    p_a, p_b = x_a / n_a, x_b / n_b
    pooled = (x_a + x_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    if se == 0:
        return 0.0
    return (p_b - p_a) / se


def _srm_p_value(n_control: int, n_treatment: int) -> float:
    """Chi-square p-value for a 50/50 split; 1.0 when perfectly balanced."""
    total = n_control + n_treatment
    if total == 0:
        return 1.0
    expected = total / 2
    chi2 = ((n_control - expected) ** 2 + (n_treatment - expected) ** 2) / expected
    # chi-square with 1 df: p = erfc(sqrt(chi2/2))
    return math.erfc(math.sqrt(chi2 / 2))


def summarize_experiment(exp: Experiment) -> dict:
    n_c, x_c = exp.exposures["control"], exp.conversions["control"]
    n_t, x_t = exp.exposures["treatment"], exp.conversions["treatment"]
    rate_c = x_c / n_c if n_c else 0.0
    rate_t = x_t / n_t if n_t else 0.0
    lift_pp = (rate_t - rate_c) * 100
    z = _z_two_proportions(n_c, x_c, n_t, x_t)
    srm_p = _srm_p_value(n_c, n_t)
    if z >= 1.96:
        verdict = "SHIP — treatment wins, significant at 95%"
    elif z <= -1.96:
        verdict = "HOLD — treatment loses, significant at 95%"
    else:
        verdict = "INCONCLUSIVE — keep the pilot running"
    if srm_p < 0.01:
        verdict += " (WARNING: sample-ratio mismatch, do not trust this result)"
    return {
        "experiment_id": exp.id,
        "control": {"exposed": n_c, "converted": x_c, "rate": round(rate_c, 4)},
        "treatment": {"exposed": n_t, "converted": x_t, "rate": round(rate_t, 4)},
        "lift_pp": round(lift_pp, 2),
        "z_score": round(z, 2),
        "srm_p_value": round(srm_p, 4),
        "verdict": verdict,
    }
