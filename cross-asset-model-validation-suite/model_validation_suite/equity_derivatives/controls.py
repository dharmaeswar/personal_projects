"""Structured equity payoff and desk-control checks.

Synthetic controls for front-office style workflows: payoff evaluation for
barrier/autocallable notes, Greeks sanity bounds, lifecycle state checks and
release gates. No real desk, trade, client or market data is represented.
"""
from dataclasses import dataclass
from math import exp, isfinite, log, sqrt
from statistics import NormalDist

__all__ = ["barrier_call_payoff", "autocallable_payoff", "bs_call_delta",
           "validate_trade_lifecycle", "release_gate"]

_N = NormalDist()


def _positive(name, value):
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be positive")


def barrier_call_payoff(spot, strike, barrier, notional=1.0, knocked_out=False):
    """Up-and-out call payoff; zero after knock-out or at/above barrier."""
    for n, v in [("spot", spot), ("strike", strike), ("barrier", barrier), ("notional", notional)]:
        _positive(n, v)
    if barrier <= strike:
        raise ValueError("barrier must exceed strike")
    if knocked_out or spot >= barrier:
        return 0.0
    return notional * max(spot - strike, 0.0) / strike


def autocallable_payoff(spot, initial, coupon_rate, autocall_level=1.0,
                        protection_level=0.7, notional=1.0):
    """One-period autocallable note payoff as a fraction of notional."""
    for n, v in [("spot", spot), ("initial", initial), ("notional", notional)]:
        _positive(n, v)
    if coupon_rate < 0 or not 0 < protection_level < autocall_level:
        raise ValueError("invalid coupon or levels")
    ratio = spot / initial
    if ratio >= autocall_level:
        return notional * (1.0 + coupon_rate)
    if ratio >= protection_level:
        return notional * (1.0 + coupon_rate / 2)
    return notional * ratio


def bs_call_delta(spot, strike, rate, vol, years):
    """Black-Scholes call delta, bounded in [0, 1]."""
    for n, v in [("spot", spot), ("strike", strike), ("vol", vol), ("years", years)]:
        _positive(n, v)
    d1 = (log(spot / strike) + (rate + 0.5 * vol * vol) * years) / (vol * sqrt(years))
    return min(1.0, max(0.0, _N.cdf(d1)))


@dataclass(frozen=True)
class LifecycleResult:
    ok: bool
    errors: tuple


_TRANSITIONS = {
    "DRAFT": {"PRICED", "CANCELLED"},
    "PRICED": {"BOOKED", "CANCELLED"},
    "BOOKED": {"CONFIRMED", "AMENDED"},
    "AMENDED": {"BOOKED", "CANCELLED"},
    "CONFIRMED": {"SETTLED"},
    "SETTLED": set(),
    "CANCELLED": set(),
}


def validate_trade_lifecycle(events):
    """Validate an ordered lifecycle; returns every illegal transition."""
    if not events:
        return LifecycleResult(False, ("empty lifecycle",))
    errors = []
    if events[0] != "DRAFT":
        errors.append("must start DRAFT")
    for a, b in zip(events, events[1:]):
        if b not in _TRANSITIONS.get(a, set()):
            errors.append(f"illegal {a}->{b}")
    return LifecycleResult(not errors, tuple(errors))


def release_gate(*, tests_passed, tests_total, parity_error, limit_breaches,
                 owner_approved):
    """Front-office release gate returning all blockers, never just first."""
    blockers = []
    if tests_total <= 0 or tests_passed < tests_total:
        blockers.append("tests incomplete")
    if not isfinite(parity_error) or abs(parity_error) > 1e-8:
        blockers.append("parity tolerance breached")
    if limit_breaches:
        blockers.append(f"{limit_breaches} limit breach(es)")
    if not owner_approved:
        blockers.append("owner approval missing")
    return {"approved": not blockers, "blockers": blockers}
