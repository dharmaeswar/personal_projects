"""Lead optimization for an insurance data-science team (Farmers addition).

Synthetic, seeded leads for a personal-lines insurer: each lead arrives
through a channel (Agent, Direct, Digital, Referral), carries a quoted
annual premium and a few observable signals, and either converts or not.
The conversion outcome is planted with a known logistic, so the model can
be checked against the truth. Nothing here is real Farmers data, a real
lead, or a claim about any real book of business.

What it answers, in the language of the Farmers Data Scientist posting:
- conversion propensity: which leads convert, judged on held-out leads;
- agency economics: cost per lead, cost per acquisition and expected value
  per lead by channel, so spend can move to the channels that earn it back;
- prioritization: with limited agent follow-up capacity, which leads get
  the call first, and how much of the expected book the top slice captures.
"""
import math
import random

CHANNELS = ("Agent", "Direct", "Digital", "Referral")

# Seeded demo costs per lead by channel (assumptions of this demo, not
# real Farmers figures). They exist so cost-per-acquisition and expected
# value per lead can be computed; change them and the economics re-derive.
COST_PER_LEAD = {"Agent": 85.0, "Direct": 40.0, "Digital": 25.0, "Referral": 60.0}


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x)) if x > -30 else 0.0


def generate_leads(n=3000, seed=20261204):
    """Return a list of synthetic lead dicts with a planted conversion outcome."""
    rng = random.Random(seed)
    leads = []
    for i in range(n):
        channel = rng.choices(
            CHANNELS, weights=[0.35, 0.25, 0.30, 0.10])[0]
        premium = round(rng.uniform(600, 4200), 2)
        prior_claims = rng.choices([0, 1, 2, 3], weights=[0.62, 0.24, 0.10, 0.04])[0]
        tenure = round(rng.uniform(0, 18), 1)  # years with prior carrier
        engagement = round(rng.betavariate(2.0, 2.5), 4)  # digital engagement, 0..1
        followups = rng.choices([0, 1, 2, 3, 4, 5], weights=[0.18, 0.30, 0.25, 0.15, 0.08, 0.04])[0]
        channel_lift = {"Agent": 0.55, "Referral": 0.45, "Direct": 0.0, "Digital": -0.25}[channel]
        logit = (
            -1.6
            + channel_lift
            + 1.8 * engagement
            + 0.28 * followups
            - 0.45 * prior_claims
            + 0.03 * tenure
            - 0.0002 * premium
        )
        converted = rng.random() < _sigmoid(logit)
        leads.append(
            {
                "lead_id": i,
                "channel": channel,
                "premium_quote": premium,
                "prior_claims": prior_claims,
                "tenure_years": tenure,
                "digital_engagement": engagement,
                "agent_followups": followups,
                "converted": converted,
            }
        )
    return leads


def lead_features(leads):
    """Design matrix + label for the conversion model (no leakage columns)."""
    channel_idx = {c: i for i, c in enumerate(CHANNELS)}
    rows, labels = [], []
    for lead in leads:
        rows.append(
            [
                lead["premium_quote"],
                lead["prior_claims"],
                lead["tenure_years"],
                lead["digital_engagement"],
                lead["agent_followups"],
                1 if lead["channel"] == "Agent" else 0,
                1 if lead["channel"] == "Referral" else 0,
                1 if lead["channel"] == "Digital" else 0,
            ]
        )
        labels.append(1 if lead["converted"] else 0)
    return rows, labels


def score_leads(leads):
    """Train the conversion model; return model, held-out metrics, probabilities.

    Uses the same from-scratch logistic regression as the churn models
    (propensity.train_logistic) so the method is identical to the retention
    work and the held-out AUC is directly comparable.
    """
    from customer_success import propensity

    rows, labels = lead_features(leads)
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, labels)
    model = propensity.train_logistic(tr_rows, tr_y)
    metrics = propensity.evaluate(model, te_rows, te_y)
    probs = propensity.predict_proba(model, rows)
    return {"model": model, "held_out": metrics, "probs": probs}


def channel_economics(leads, probs):
    """Per-channel economics: conversion, cost per acquisition, expected value.

    Expected value per lead = mean(p_convert) x mean premium of converted
    leads - cost per lead. Cost per acquisition = total channel cost /
    actual conversions (None when a channel converted nobody).
    """
    out = {}
    for channel in CHANNELS:
        idx = [i for i, lead in enumerate(leads) if lead["channel"] == channel]
        if not idx:
            continue
        converted = [leads[i] for i in idx if leads[i]["converted"]]
        cost = COST_PER_LEAD[channel] * len(idx)
        mean_p = sum(probs[i] for i in idx) / len(idx)
        mean_premium = (
            sum(lead["premium_quote"] for lead in converted) / len(converted)
            if converted else 0.0
        )
        out[channel] = {
            "leads": len(idx),
            "conversions": len(converted),
            "conversion_rate": round(len(converted) / len(idx), 3),
            "cost_per_lead": COST_PER_LEAD[channel],
            "total_cost": round(cost, 2),
            "cost_per_acquisition": (
                round(cost / len(converted), 2) if converted else None
            ),
            "expected_value_per_lead": round(mean_p * mean_premium - COST_PER_LEAD[channel], 2),
        }
    return out


def prioritize_leads(leads, probs, capacity=300):
    """Rank leads by expected value and take the top `capacity` for follow-up.

    Expected value of a lead = p(convert) x premium_quote - cost per lead.
    Returns the ranked slice plus what it captures: share of total expected
    conversions, expected premium in the slice, and its follow-up cost.
    """
    scored = []
    for lead, p in zip(leads, probs):
        ev = p * lead["premium_quote"] - COST_PER_LEAD[lead["channel"]]
        scored.append((ev, p, lead))
    scored.sort(key=lambda item: item[0], reverse=True)
    top = scored[:capacity]
    total_expected = sum(p for _, p, _ in scored)
    captured = sum(p for _, p, _ in top)
    return {
        "capacity": capacity,
        "top_lead_ids": [lead["lead_id"] for _, _, lead in top],
        "capture_share": round(captured / total_expected, 3) if total_expected else 0.0,
        "expected_premium": round(sum(p * lead["premium_quote"] for _, p, lead in top), 2),
        "followup_cost": round(sum(COST_PER_LEAD[lead["channel"]] for _, _, lead in top), 2),
    }
