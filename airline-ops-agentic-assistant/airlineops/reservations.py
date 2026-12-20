"""Reservations & Care predictive analytics + model monitoring (synthetic).

Added Dec 19, 2026 for Delta Associate Data Scientist Ref 35329:
feature engineering from JSON interaction records, a transparent
escalation-risk scorer, NLP topic counts, evaluation metrics, and
population-stability (PSI) drift monitoring with a recalibration flag.
No real passenger data; deterministic and offline.
"""
from __future__ import annotations
import json, math, re
from collections import Counter

TOPICS = {
    "rebooking": {"rebook", "change", "flight", "cancelled", "delay"},
    "refund": {"refund", "money", "charge", "fare"},
    "baggage": {"bag", "baggage", "luggage", "lost"},
    "status": {"status", "gate", "seat", "upgrade"},
}

def parse_records(payload: str) -> list[dict]:
    rows = json.loads(payload)
    if not isinstance(rows, list):
        raise ValueError("expected a JSON list of interaction records")
    out = []
    for r in rows:
        if not isinstance(r, dict) or "text" not in r:
            raise ValueError("each record needs a text field")
        out.append({
            "text": str(r["text"]),
            "wait_minutes": float(r.get("wait_minutes", 0)),
            "transfers": int(r.get("transfers", 0)),
            "repeat_contact": bool(r.get("repeat_contact", False)),
            "label": r.get("label"),
        })
    return out

def topic_of(text: str) -> str:
    words = set(re.findall(r"[a-z]+", text.lower()))
    scores = {t: len(words & kw) for t, kw in TOPICS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "other"

def features(rec: dict) -> dict:
    words = re.findall(r"[a-z]+", rec["text"].lower())
    return {
        "topic": topic_of(rec["text"]),
        "word_count": len(words),
        "wait_minutes": rec["wait_minutes"],
        "transfers": rec["transfers"],
        "repeat_contact": int(rec["repeat_contact"]),
        "negative": int(bool(set(words) & {"angry", "frustrated", "terrible", "unacceptable"})),
    }

def escalation_risk(f: dict) -> float:
    z = (-2.2 + 0.035 * f["wait_minutes"] + 0.7 * f["transfers"]
         + 0.9 * f["repeat_contact"] + 1.1 * f["negative"])
    return round(1 / (1 + math.exp(-z)), 4)

def evaluate(records: list[dict], threshold: float = 0.5) -> dict:
    tp = fp = fn = tn = 0
    for r in records:
        if r["label"] is None:
            continue
        pred = escalation_risk(features(r)) >= threshold
        actual = bool(r["label"])
        tp += pred and actual; fp += pred and not actual
        fn += (not pred) and actual; tn += (not pred) and not actual
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4)}

def psi(expected: list[float], actual: list[float], bins: int = 5) -> float:
    """Population Stability Index of score distributions."""
    def shares(xs):
        counts = [0] * bins
        for x in xs:
            counts[min(bins - 1, int(x * bins))] += 1
        return [(c + 0.5) / (len(xs) + 0.5 * bins) for c in counts]
    e, a = shares(expected), shares(actual)
    return round(sum((ai - ei) * math.log(ai / ei) for ei, ai in zip(e, a)), 4)

def monitor(baseline: list[dict], current: list[dict]) -> dict:
    base_scores = [escalation_risk(features(r)) for r in baseline]
    cur_scores = [escalation_risk(features(r)) for r in current]
    drift = psi(base_scores, cur_scores)
    return {
        "baseline_n": len(baseline), "current_n": len(current),
        "baseline_mean_risk": round(sum(base_scores) / len(base_scores), 4),
        "current_mean_risk": round(sum(cur_scores) / len(cur_scores), 4),
        "psi": drift,
        "recalibrate": drift >= 0.2,
        "current_topics": dict(Counter(topic_of(r["text"]) for r in current)),
        "evaluation": evaluate(current),
    }
