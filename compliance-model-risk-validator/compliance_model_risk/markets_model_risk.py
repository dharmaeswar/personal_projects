"""Markets model-risk testing: back-testing, benchmarking, stress, monitoring.

Mirrors first-line model-risk work for a markets business: independent
back-testing of a risk forecast, benchmarking against an alternative
specification, stress-testing inputs to their boundaries, and an ongoing
monitoring plan with thresholds and escalation. Synthetic data only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class BacktestResult:
    observations: int
    exceptions: int
    exception_rate: float
    expected_rate: float
    kupiec_lr: float
    verdict: str  # PASS / WATCH / FAIL


def backtest_var(losses, var_forecasts, confidence=0.99):
    """Exception back-test of a VaR-style forecast with Kupiec LR test."""
    if len(losses) != len(var_forecasts) or not losses:
        raise ValueError("losses and forecasts must be non-empty and aligned")
    n = len(losses)
    x = sum(1 for loss, var in zip(losses, var_forecasts) if loss > var)
    p = 1.0 - confidence
    rate = x / n
    # Kupiec proportion-of-failures likelihood ratio (chi2, 1 dof)
    def ll(prob, k):
        prob = min(max(prob, 1e-12), 1 - 1e-12)
        return k * math.log(prob) + (n - k) * math.log(1 - prob)
    lr = -2.0 * (ll(p, x) - ll(rate if 0 < rate < 1 else p, x))
    if lr <= 3.84:
        verdict = "PASS"
    elif lr <= 6.63:
        verdict = "WATCH"
    else:
        verdict = "FAIL"
    return BacktestResult(n, x, rate, p, round(lr, 4), verdict)


def benchmark_specs(primary, alternative, tolerance=0.05):
    """Compare a primary model output series to an alternative specification."""
    if len(primary) != len(alternative) or not primary:
        raise ValueError("series must be non-empty and aligned")
    diffs = [abs(a - b) / max(abs(a), 1e-9) for a, b in zip(primary, alternative)]
    mean_rel = sum(diffs) / len(diffs)
    return {
        "mean_rel_diff": round(mean_rel, 6),
        "max_rel_diff": round(max(diffs), 6),
        "within_tolerance": mean_rel <= tolerance,
        "breaches": sum(1 for d in diffs if d > tolerance),
    }


def stress_inputs(model_fn, base_inputs, shocks=(-0.5, -0.25, 0.25, 0.5, 1.0)):
    """One-factor stress of each input, including extreme boundary shocks.

    Returns per-input output range and flags non-monotonic or explosive
    responses (output moving >10x the input shock, relatively).
    """
    base_out = model_fn(dict(base_inputs))
    report = {}
    for name, value in base_inputs.items():
        outputs = []
        for shock in shocks:
            stressed = dict(base_inputs)
            stressed[name] = value * (1 + shock) if value != 0 else shock
            outputs.append(model_fn(stressed))
        span = max(outputs) - min(outputs)
        rel_span = span / max(abs(base_out), 1e-9)
        report[name] = {
            "base_output": base_out,
            "stressed_outputs": outputs,
            "rel_span": round(rel_span, 6),
            "explosive": rel_span > 10.0,
            "monotonic": outputs == sorted(outputs) or outputs == sorted(outputs, reverse=True),
        }
    return report


@dataclass
class MonitoringPlan:
    metric: str
    warn_threshold: float
    breach_threshold: float
    owner: str

    def evaluate(self, value):
        if value >= self.breach_threshold:
            return {"status": "BREACH", "escalate_to": self.owner,
                    "action": "escalate to model owner and validation"}
        if value >= self.warn_threshold:
            return {"status": "WARN", "escalate_to": self.owner,
                    "action": "notify owner, increase monitoring frequency"}
        return {"status": "OK", "escalate_to": None, "action": "continue monitoring"}


def algo_post_implementation_review(checks):
    """Post-implementation review gate for a proprietary trading algorithm.

    checks: dict of required evidence -> bool (code review, strategy change
    log, independent component testing, conduct/FX Global Code attestation).
    """
    required = ["code_review", "strategy_change_log",
                "independent_testing", "conduct_attestation"]
    missing = [c for c in required if not checks.get(c)]
    return {"approved": not missing, "missing_evidence": missing,
            "verdict": "APPROVE" if not missing else "HOLD"}
