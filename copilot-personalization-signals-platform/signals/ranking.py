"""Personalised feed ranking, experiments and LLM evaluation.

Kraken/Payward Intelligence & Personalisation update (Dec 17, 2026):
rank market/news/insight cards for a user from affinity, recency and
quality; assign users to experiment arms behind a flag; score A/B
outcomes; and evaluate LLM-generated insights offline (groundedness,
relevance) and online (click/save outcomes), checking whether judge
scores track real user outcomes. Deterministic, synthetic-data only.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    card_id: str
    category: str            # e.g. asset, news, insight
    topics: tuple[str, ...]
    age_hours: float
    quality: float           # 0..1 editorial/model quality


@dataclass(frozen=True)
class RankedCard:
    card_id: str
    score: float
    reasons: tuple[str, ...]


def rank_cards(cards, affinity: dict[str, float], limit: int = 10,
               max_per_category: int = 4, half_life_hours: float = 12.0):
    """Score = quality * recency decay * (1 + topic affinity).

    Diversity cap keeps one category from filling the feed.
    """
    scored = []
    for card in cards:
        if not 0.0 <= card.quality <= 1.0 or card.age_hours < 0:
            raise ValueError(f"bad card {card.card_id}")
        aff = sum(affinity.get(t, 0.0) for t in card.topics)
        decay = 0.5 ** (card.age_hours / half_life_hours)
        score = card.quality * decay * (1.0 + aff)
        reasons = []
        if aff > 0:
            reasons.append("matches your interests")
        if card.age_hours <= 2:
            reasons.append("fresh")
        if card.quality >= 0.8:
            reasons.append("high quality")
        scored.append((score, card, tuple(reasons)))
    scored.sort(key=lambda x: (-x[0], x[1].card_id))
    out, per_cat = [], {}
    for score, card, reasons in scored:
        if per_cat.get(card.category, 0) >= max_per_category:
            continue
        per_cat[card.category] = per_cat.get(card.category, 0) + 1
        out.append(RankedCard(card.card_id, round(score, 6), reasons))
        if len(out) >= limit:
            break
    return out


def assign_arm(user_id: str, experiment: str, arms=("control", "treatment"),
               weights=None) -> str:
    """Stable hash assignment: same user+experiment -> same arm."""
    if not arms:
        raise ValueError("no arms")
    weights = weights or [1.0] * len(arms)
    if len(weights) != len(arms) or sum(weights) <= 0:
        raise ValueError("bad weights")
    digest = hashlib.sha256(f"{experiment}:{user_id}".encode()).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    total = sum(weights)
    acc = 0.0
    for arm, w in zip(arms, weights):
        acc += w / total
        if bucket < acc:
            return arm
    return arms[-1]


def ab_summary(events) -> dict:
    """events: iterable of (arm, clicked_bool). Returns per-arm CTR and
    lift of treatment vs control with a plain two-proportion z-score."""
    stats: dict[str, list[int]] = {}
    for arm, clicked in events:
        s = stats.setdefault(arm, [0, 0])
        s[0] += 1
        s[1] += 1 if clicked else 0
    out = {arm: {"n": n, "clicks": c, "ctr": round(c / n, 6) if n else 0.0}
           for arm, (n, c) in sorted(stats.items())}
    if "control" in stats and "treatment" in stats:
        n1, c1 = stats["control"]
        n2, c2 = stats["treatment"]
        p1, p2 = c1 / n1, c2 / n2
        pooled = (c1 + c2) / (n1 + n2)
        se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2)) or 1e-12
        out["lift"] = round(p2 - p1, 6)
        out["z"] = round((p2 - p1) / se, 4)
    return out


def evaluate_insights(rows) -> dict:
    """rows: dicts with grounded, relevant (0..1 judge scores) and
    clicked (bool online outcome). Reports mean judge scores, pass rate
    at >=0.7 both, and CTR split by pass/fail so judge quality is tied
    to real outcomes, not judge scores alone."""
    if not rows:
        return {"n": 0}
    passed = [r for r in rows if r["grounded"] >= 0.7 and r["relevant"] >= 0.7]
    failed = [r for r in rows if r not in passed]
    def ctr(group):
        return round(sum(1 for r in group if r["clicked"]) / len(group), 6) if group else None
    return {
        "n": len(rows),
        "mean_grounded": round(sum(r["grounded"] for r in rows) / len(rows), 6),
        "mean_relevant": round(sum(r["relevant"] for r in rows) / len(rows), 6),
        "pass_rate": round(len(passed) / len(rows), 6),
        "ctr_pass": ctr(passed),
        "ctr_fail": ctr(failed),
    }
