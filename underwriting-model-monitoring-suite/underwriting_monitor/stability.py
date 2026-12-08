"""Stability checks: is the model's behaviour steady month to month?

* Score-distribution stability: mean and standard-deviation shift of
  the risk score between the reference book and the current month.
* Decision-mix stability: how far each decision share (standard /
  rated / decline) moved.
* Override rate: the share of decisions an underwriter overrode. A
  rising override rate means the model is losing the underwriters'
  trust, even when the score distribution looks stable.
"""
from __future__ import annotations

import statistics

from .data import Application, decision_mix

MEAN_SHIFT_WARN = 0.05
MIX_SHIFT_WARN = 0.05
OVERRIDE_WARN = 0.08


def score_stability(reference: list[Application],
                    current: list[Application]) -> dict:
    ref_scores = [a.risk_score for a in reference]
    cur_scores = [a.risk_score for a in current]
    ref_mean = statistics.fmean(ref_scores)
    cur_mean = statistics.fmean(cur_scores)
    ref_sd = statistics.pstdev(ref_scores)
    cur_sd = statistics.pstdev(cur_scores)
    mean_shift = round(abs(cur_mean - ref_mean), 4)
    return {
        "reference_mean": round(ref_mean, 4),
        "current_mean": round(cur_mean, 4),
        "mean_shift": mean_shift,
        "reference_sd": round(ref_sd, 4),
        "current_sd": round(cur_sd, 4),
        "sd_shift": round(abs(cur_sd - ref_sd), 4),
        "flag": "watch" if mean_shift >= MEAN_SHIFT_WARN else "pass",
    }


def decision_mix_stability(reference: list[Application],
                           current: list[Application]) -> dict:
    ref_mix = decision_mix(reference)
    cur_mix = decision_mix(current)
    shifts = {k: round(abs(cur_mix[k] - ref_mix[k]), 4) for k in ref_mix}
    worst = max(shifts.values())
    return {
        "reference_mix": ref_mix,
        "current_mix": cur_mix,
        "shifts": shifts,
        "worst_shift": worst,
        "flag": "watch" if worst >= MIX_SHIFT_WARN else "pass",
    }


def override_rate(book: list[Application]) -> dict:
    if not book:
        return {"override_rate": 0.0, "n_overridden": 0, "n": 0,
                "flag": "pass"}
    n = sum(1 for a in book if a.overridden)
    rate = round(n / len(book), 4)
    return {
        "override_rate": rate,
        "n_overridden": n,
        "n": len(book),
        "flag": "watch" if rate >= OVERRIDE_WARN else "pass",
    }
