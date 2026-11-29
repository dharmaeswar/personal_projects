"""Synthetic on-device risk-signal generator.

Produces seeded, realistic-looking on-device risk-signal events: the kind of
records a fraud-detection platform for a payments service would collect from
a device before a transaction is approved. Every event carries device
context, transaction context, a risk score from a simple rules-based scorer,
and a ground-truth fraud label.

All data is synthetic and seeded. No real device, user, or transaction data
is used, and nothing here is a claim about any real payment service.
"""

from __future__ import annotations

import random

DEVICE_MODELS = ["phone-a", "phone-b", "phone-c", "tablet-a", "watch-a"]
OS_VERSIONS = ["17.4", "17.5", "18.0", "18.1", "18.2"]
CHANNELS = ["in-store", "in-app", "web"]
MERCHANT_CATEGORIES = ["grocery", "electronics", "travel", "food", "retail"]


def generate_events(n_events: int, seed: int = 42) -> list[dict]:
    """Generate ``n_events`` synthetic risk-signal events.

    Fraud is rarer than legitimate traffic (about 4% of events) and, on
    average, carries a higher risk score, larger amounts, newer devices,
    and night-time / cross-border flags more often than legitimate events.
    """
    rng = random.Random(seed)
    events = []
    for i in range(n_events):
        is_fraud = rng.random() < 0.04
        amount = round(rng.lognormvariate(3.4, 1.1), 2)
        if is_fraud:
            amount = round(amount * rng.uniform(1.5, 4.0), 2)
        new_device = rng.random() < (0.55 if is_fraud else 0.08)
        night = rng.random() < (0.45 if is_fraud else 0.12)
        cross_border = rng.random() < (0.40 if is_fraud else 0.06)
        velocity = rng.randint(1, 12) if is_fraud else rng.randint(1, 4)
        score = _risk_score(amount, new_device, night, cross_border, velocity, rng)
        events.append(
            {
                "event_id": f"evt-{i:06d}",
                "device_model": rng.choice(DEVICE_MODELS),
                "os_version": rng.choice(OS_VERSIONS),
                "channel": rng.choice(CHANNELS),
                "merchant_category": rng.choice(MERCHANT_CATEGORIES),
                "amount": amount,
                "new_device": new_device,
                "night_transaction": night,
                "cross_border": cross_border,
                "txn_velocity_1h": velocity,
                "risk_score": round(score, 4),
                "is_fraud": is_fraud,
            }
        )
    return events


def _risk_score(amount, new_device, night, cross_border, velocity, rng):
    """A transparent rules-based scorer: weighted signals plus small noise."""
    score = 0.10
    score += 0.25 if new_device else 0.0
    score += 0.15 if night else 0.0
    score += 0.20 if cross_border else 0.0
    score += min(velocity, 10) * 0.02
    score += min(amount, 500.0) / 500.0 * 0.10
    score += rng.uniform(-0.03, 0.03)
    return max(0.0, min(1.0, score))


def score_distribution(events: list[dict]) -> dict:
    """Mean risk score split by label, for a quick sanity check."""
    out = {}
    for label in (True, False):
        scores = [e["risk_score"] for e in events if e["is_fraud"] is label]
        out["fraud" if label else "legit"] = {
            "count": len(scores),
            "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
        }
    return out
