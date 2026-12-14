"""Insurance fraud-intelligence casework analytics (Dec 13, 2026).

Synthetic, seeded insurance identity cases for a Fraud Intelligence Team
workflow: investigate and label cases at scale, keep ambiguous edge cases
visible instead of forcing a label, quantify emerging attack patterns and
loss avoided, and turn frontline casework into feature-gap signals for
Product and Data Science. No real insurer, policyholder, or claim data.
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass

ATTACKS = ("synthetic_identity", "account_takeover", "first_party_misrepresentation",
           "premium_finance_abuse", "legitimate")
CHANNELS = ("online_quote", "agent", "call_center", "partner_api")


@dataclass(frozen=True)
class InsuranceCase:
    case_id: str
    day: int
    attack: str
    channel: str
    premium_usd: float
    identity_score: float      # 0..1, higher = stronger identity match
    device_reuse: int
    address_mismatch: bool
    velocity_24h: int
    label: str                 # fraud / legitimate / ambiguous


def generate_cases(n: int = 4000, seed: int = 20261213) -> list[InsuranceCase]:
    rng = random.Random(seed)
    cases = []
    for i in range(n):
        day = rng.randint(1, 60)
        # Emerging pattern: synthetic identity share rises after day 40.
        weights = [0.10, 0.06, 0.08, 0.04, 0.72] if day <= 40 else [0.24, 0.06, 0.08, 0.04, 0.58]
        attack = rng.choices(ATTACKS, weights)[0]
        fraud = attack != "legitimate"
        score = rng.betavariate(2, 6) if fraud else rng.betavariate(7, 2)
        device = rng.randint(2, 9) if attack == "synthetic_identity" else rng.randint(0, 3)
        mismatch = rng.random() < (0.55 if fraud else 0.08)
        velocity = rng.randint(4, 18) if fraud else rng.randint(0, 5)
        # Ambiguous band: mid identity score with mixed signals stays unlabeled.
        if 0.35 <= score <= 0.60 and mismatch == (velocity >= 6):
            label = "ambiguous"
        else:
            label = "fraud" if fraud else "legitimate"
        cases.append(InsuranceCase(
            f"INS-{i:05d}", day, attack, rng.choice(CHANNELS),
            round(rng.uniform(400, 6000), 2), round(score, 4), device,
            mismatch, velocity, label))
    return cases


def label_summary(cases: list[InsuranceCase]) -> dict:
    counts = Counter(c.label for c in cases)
    total = len(cases) or 1
    return {"total": len(cases), **{k: counts.get(k, 0) for k in
            ("fraud", "legitimate", "ambiguous")},
            "ambiguous_share": round(counts.get("ambiguous", 0) / total, 4)}


def review_queue(cases: list[InsuranceCase], limit: int = 50) -> list[dict]:
    """Ambiguous cases first, ranked by premium at risk x signal strength."""
    rows = []
    for c in cases:
        if c.label != "ambiguous":
            continue
        risk = c.premium_usd * (1 - c.identity_score) * (1 + 0.1 * c.device_reuse)
        rows.append({"case_id": c.case_id, "attack_hint": c.attack,
                     "channel": c.channel, "premium_usd": c.premium_usd,
                     "identity_score": c.identity_score, "risk_usd": round(risk, 2)})
    return sorted(rows, key=lambda r: r["risk_usd"], reverse=True)[:limit]


def emerging_patterns(cases: list[InsuranceCase], split_day: int = 40) -> list[dict]:
    base = [c for c in cases if c.day <= split_day]
    recent = [c for c in cases if c.day > split_day]
    def shares(rows):
        counts = Counter(c.attack for c in rows)
        return {a: counts.get(a, 0) / (len(rows) or 1) for a in ATTACKS}
    b, r = shares(base), shares(recent)
    out = []
    for a in ATTACKS:
        recent_rows = [c for c in recent if c.attack == a]
        out.append({"attack": a, "baseline_share": round(b[a], 4),
                    "recent_share": round(r[a], 4),
                    "share_shift_pp": round(100 * (r[a] - b[a]), 2),
                    "recent_premium_usd": round(sum(c.premium_usd for c in recent_rows), 2)})
    return sorted(out, key=lambda x: x["share_shift_pp"], reverse=True)


def loss_avoided(cases: list[InsuranceCase], catch_rate: float = 0.8) -> dict:
    """Premium exposure on labeled fraud, and the share a control would avoid."""
    fraud = [c for c in cases if c.label == "fraud"]
    exposure = round(sum(c.premium_usd for c in fraud), 2)
    return {"labeled_fraud_cases": len(fraud), "premium_exposure_usd": exposure,
            "catch_rate": catch_rate,
            "loss_avoided_usd": round(exposure * catch_rate, 2)}


def feature_gaps(cases: list[InsuranceCase]) -> list[dict]:
    """Signal separation fraud vs legitimate: weak separators are feature gaps."""
    fraud = [c for c in cases if c.label == "fraud"]
    legit = [c for c in cases if c.label == "legitimate"]
    def mean(rows, fn):
        return sum(fn(c) for c in rows) / (len(rows) or 1)
    signals = {
        "identity_score": lambda c: c.identity_score,
        "device_reuse": lambda c: float(c.device_reuse),
        "address_mismatch": lambda c: float(c.address_mismatch),
        "velocity_24h": lambda c: float(c.velocity_24h),
    }
    rows = []
    for name, fn in signals.items():
        fm, lm = mean(fraud, fn), mean(legit, fn)
        rows.append({"signal": name, "fraud_mean": round(fm, 4),
                     "legitimate_mean": round(lm, 4),
                     "separation": round(abs(fm - lm), 4)})
    return sorted(rows, key=lambda r: r["separation"])


def channel_narrative(cases: list[InsuranceCase]) -> list[dict]:
    groups: dict[str, list[InsuranceCase]] = defaultdict(list)
    for c in cases:
        groups[c.channel].append(c)
    rows = []
    for channel, group in sorted(groups.items()):
        fraud = [c for c in group if c.label == "fraud"]
        rows.append({"channel": channel, "cases": len(group),
                     "fraud_rate": round(len(fraud) / len(group), 4),
                     "premium_at_risk_usd": round(sum(c.premium_usd for c in fraud), 2)})
    return sorted(rows, key=lambda r: r["premium_at_risk_usd"], reverse=True)


def run() -> dict:
    cases = generate_cases()
    return {"labels": label_summary(cases),
            "queue_top5": review_queue(cases, 5),
            "emerging": emerging_patterns(cases),
            "loss_avoided": loss_avoided(cases),
            "feature_gaps": feature_gaps(cases),
            "channels": channel_narrative(cases)}


if __name__ == "__main__":
    import json
    print(json.dumps(run(), indent=2))
