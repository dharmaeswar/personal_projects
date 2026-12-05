"""Research-to-production model delivery pipeline.

Moves a quantitative pricing model from research through validation,
sandbox evaluation, and production deployment, with a written audit
trail at every promotion decision — the governance a production quant
system needs before a model touches live investment decisions.

A model candidate is any pricing callable with the signature
``price(S, K, T, r, sigma, option)`` plus a Greeks callable with the
same signature returning a dict with ``delta`` and ``gamma``. The
validation gates are:

- ``reprice_gate`` — the candidate must reprice a set of benchmark
  cases against closed-form Black-Scholes within a tolerance.
- ``greeks_gate`` — call delta must stay in [0, 1] and gamma >= 0.
- ``stability_gate`` — a call price must not fall as spot rises.

A candidate advances one stage at a time (research -> validation ->
sandbox -> production) and only when every gate for that stage passes;
a failed gate blocks promotion and is recorded. ``monitor`` compares
live production outputs against the sandbox baseline and flags drift
beyond a threshold, so a degraded model is caught, not silently kept.

Pure standard library.
"""

from dataclasses import dataclass, field

from .black_scholes import bs_greeks, bs_price

STAGES = ("research", "validation", "sandbox", "production")


@dataclass
class ModelCandidate:
    """A pricing model proposed for production delivery."""

    name: str
    version: str
    owner: str
    price_fn: object  # price(S, K, T, r, sigma, option) -> float
    greeks_fn: object  # greeks(S, K, T, r, sigma, option) -> {"delta":..,"gamma":..}


@dataclass
class GateResult:
    name: str
    passed: bool
    detail: str


@dataclass
class AuditEntry:
    stage: str
    decision: str  # "promoted" or "blocked"
    reason: str


def reprice_gate(candidate, cases, tolerance=0.05):
    """Candidate must reprice every benchmark case within tolerance.

    ``cases`` is a list of (S, K, T, r, sigma, option) tuples; the
    benchmark is closed-form Black-Scholes. Returns a GateResult whose
    detail names the worst absolute repricing error.
    """
    worst = 0.0
    worst_case = None
    for case in cases:
        expected = bs_price(*case)
        got = candidate.price_fn(*case)
        err = abs(got - expected)
        if err > worst:
            worst, worst_case = err, case
    passed = worst <= tolerance
    return GateResult(
        "reprice",
        passed,
        "worst repricing error %.4f on %s (tolerance %.4f)"
        % (worst, worst_case, tolerance),
    )


def greeks_gate(candidate, S, K, T, r, sigma, option="call"):
    """Call delta must lie in [0, 1] and gamma must be non-negative."""
    greeks = candidate.greeks_fn(S, K, T, r, sigma, option)
    delta, gamma = greeks["delta"], greeks["gamma"]
    if option == "call":
        passed = 0.0 <= delta <= 1.0 and gamma >= 0.0
    else:
        passed = -1.0 <= delta <= 0.0 and gamma >= 0.0
    return GateResult(
        "greeks",
        passed,
        "delta %.4f, gamma %.4f for %s S=%.1f K=%.1f" % (delta, gamma, option, S, K),
    )


def stability_gate(candidate, spots, K, T, r, sigma, option="call"):
    """A call price must not fall as spot rises (no arbitrage)."""
    prices = [candidate.price_fn(S, K, T, r, sigma, option) for S in spots]
    drops = [
        (spots[i], prices[i], prices[i + 1])
        for i in range(len(prices) - 1)
        if prices[i + 1] < prices[i] - 1e-9
    ]
    passed = not drops
    detail = (
        "monotone across %d spots" % len(spots)
        if passed
        else "price fell at spot %.1f (%.4f -> %.4f)" % drops[0]
    )
    return GateResult("stability", passed, detail)


class DeliveryPipeline:
    """One candidate's journey through the delivery stages."""

    def __init__(self, candidate):
        self.candidate = candidate
        self.stage = "research"
        self.audit = [AuditEntry("research", "promoted", "candidate registered")]

    def advance(self, gates):
        """Promote to the next stage only if every gate passes.

        Returns True when promoted, False when blocked. Either way the
        decision and its reason are written to the audit trail.
        """
        if self.stage == "production":
            self.audit.append(
                AuditEntry("production", "blocked", "already in production")
            )
            return False
        failed = [g for g in gates if not g.passed]
        next_stage = STAGES[STAGES.index(self.stage) + 1]
        if failed:
            self.audit.append(
                AuditEntry(
                    self.stage,
                    "blocked",
                    "promotion to %s blocked: %s"
                    % (next_stage, "; ".join(g.name for g in failed)),
                )
            )
            return False
        self.stage = next_stage
        self.audit.append(
            AuditEntry(
                next_stage,
                "promoted",
                "all %d gates passed: %s"
                % (len(gates), ", ".join(g.name for g in gates)),
            )
        )
        return True


def monitor(baseline_prices, live_prices, threshold=0.05):
    """Flag drift between sandbox baseline and live production outputs.

    Returns a dict with the mean absolute deviation, the number of
    outputs beyond the threshold, and whether the model is flagged.
    """
    if len(baseline_prices) != len(live_prices):
        raise ValueError("baseline and live series must have equal length")
    if not baseline_prices:
        raise ValueError("price series must be non-empty")
    diffs = [abs(l - b) for b, l in zip(baseline_prices, live_prices)]
    breaches = sum(1 for d in diffs if d > threshold)
    mad = sum(diffs) / len(diffs)
    return {
        "mean_abs_deviation": mad,
        "breaches": breaches,
        "flagged": mad > threshold or breaches > 0,
    }


def bs_candidate(name, version, owner):
    """Build a candidate around the closed-form Black-Scholes model."""
    return ModelCandidate(name, version, owner, bs_price, bs_greeks)
