"""Cardmember servicing + conversational-AI analytics (synthetic, seeded).

Added Dec 11, 2026 for a Global Servicing Data Science style role: measure
whether an agentic servicing assistant resolves contacts safely, by intent,
without hurting satisfaction or driving repeat contacts. All data synthetic;
no real cardmember, account, or institution data, and no real LLM calls --
the assistant is a deterministic keyword intent classifier stand-in.
"""
import math
import random
from collections import Counter, defaultdict

INTENTS = ["dispute_charge", "make_payment", "rewards_balance",
           "credit_limit", "fraud_alert", "travel_notice"]
_KEYWORDS = {
    "dispute_charge": ["dispute", "charge", "refund"],
    "make_payment": ["payment", "pay", "due date"],
    "rewards_balance": ["points", "rewards", "miles"],
    "credit_limit": ["limit", "increase", "credit line"],
    "fraud_alert": ["fraud", "stolen", "unauthorized"],
    "travel_notice": ["travel", "trip", "abroad"],
}
_TEMPLATES = {
    "dispute_charge": "I want to dispute this charge and get a refund",
    "make_payment": "When is my payment due date, I want to pay",
    "rewards_balance": "How many rewards points and miles do I have",
    "credit_limit": "Can I increase my credit limit and credit line",
    "fraud_alert": "This looks like fraud, unauthorized and stolen",
    "travel_notice": "I travel abroad on a trip next week",
}
# Planted assistant resolution lift by intent (simple intents gain most).
_LIFT = {"dispute_charge": 0.02, "make_payment": 0.10, "rewards_balance": 0.12,
         "credit_limit": 0.05, "fraud_alert": -0.01, "travel_notice": 0.11}
_BASE = {"dispute_charge": 0.62, "make_payment": 0.78, "rewards_balance": 0.82,
         "credit_limit": 0.66, "fraud_alert": 0.70, "travel_notice": 0.80}


def generate_contacts(n=6000, seed=26017933):
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        intent = rng.choice(INTENTS)
        arm = "assistant" if rng.random() < 0.5 else "human"
        p = _BASE[intent] + (_LIFT[intent] if arm == "assistant" else 0.0)
        resolved = rng.random() < p
        repeat = rng.random() < (0.08 if resolved else 0.34)
        csat = min(5, max(1, round(rng.gauss(4.4 if resolved else 3.1, 0.8))))
        handle = rng.gauss(4.2 if arm == "assistant" else 7.5, 1.5)
        rows.append({"contact_id": i, "intent": intent, "arm": arm,
                     "message": _TEMPLATES[intent], "resolved": resolved,
                     "repeat_7d": repeat, "csat": csat,
                     "handle_minutes": round(max(0.5, handle), 2)})
    # Injected quality issues for the gate to catch.
    rows += [dict(rows[0]), dict(rows[1])]
    rows.append({**rows[2], "contact_id": n, "csat": None})
    return rows


def quality_gate(rows):
    seen, clean, rejected = set(), [], Counter()
    for r in rows:
        if r["contact_id"] in seen:
            rejected["duplicate_contact_id"] += 1
        elif r["csat"] is None or r["intent"] not in INTENTS:
            rejected["missing_or_invalid_field"] += 1
        else:
            seen.add(r["contact_id"]); clean.append(r)
    return clean, dict(rejected)


def classify_intent(message):
    text = message.lower()
    scores = {k: sum(w in text for w in ws) for k, ws in _KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "unknown"


def intent_evaluation(rows):
    correct = sum(classify_intent(r["message"]) == r["intent"] for r in rows)
    per = {}
    for intent in INTENTS:
        sub = [r for r in rows if r["intent"] == intent]
        per[intent] = round(
            sum(classify_intent(r["message"]) == intent for r in sub)
            / len(sub), 4) if sub else None
    return {"accuracy": round(correct / len(rows), 4), "per_intent_recall": per}


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p, d = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))


def two_proportion_z(k1, n1, k2, n2):
    p1, p2 = k1 / n1, k2 / n2
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se if se else 0.0
    return round(z, 3), round(math.erfc(abs(z) / math.sqrt(2)), 6)


def arm_summary(rows):
    out = {}
    for arm in ("assistant", "human"):
        sub = [r for r in rows if r["arm"] == arm]
        res = sum(r["resolved"] for r in sub)
        out[arm] = {
            "n": len(sub), "resolution_rate": round(res / len(sub), 4),
            "resolution_wilson95": wilson(res, len(sub)),
            "repeat_7d_rate": round(sum(r["repeat_7d"] for r in sub) / len(sub), 4),
            "mean_csat": round(sum(r["csat"] for r in sub) / len(sub), 3),
            "mean_handle_minutes": round(
                sum(r["handle_minutes"] for r in sub) / len(sub), 2)}
    a, h = out["assistant"], out["human"]
    z, p = two_proportion_z(round(a["resolution_rate"] * a["n"]), a["n"],
                            round(h["resolution_rate"] * h["n"]), h["n"])
    out["resolution_lift"] = round(a["resolution_rate"] - h["resolution_rate"], 4)
    out["resolution_z"], out["resolution_p"] = z, p
    return out


def intent_segments(rows):
    seg = defaultdict(list)
    for r in rows:
        seg[(r["intent"], r["arm"])].append(r)
    out = {}
    for intent in INTENTS:
        entry = {}
        for arm in ("assistant", "human"):
            sub = seg[(intent, arm)]
            entry[arm] = round(sum(r["resolved"] for r in sub) / len(sub), 4)
        entry["lift"] = round(entry["assistant"] - entry["human"], 4)
        # Guardrail: never auto-contain fraud/dispute on a negative lift.
        entry["recommendation"] = (
            "route_to_human" if intent in ("fraud_alert", "dispute_charge")
            and entry["lift"] <= 0.05 else "assistant_ok_with_monitoring")
        out[intent] = entry
    return out


def servicing_report(n=6000, seed=26017933):
    raw = generate_contacts(n, seed)
    clean, rejected = quality_gate(raw)
    return {"raw_rows": len(raw), "clean_rows": len(clean),
            "rejected": rejected, "intent_eval": intent_evaluation(clean),
            "arms": arm_summary(clean), "by_intent": intent_segments(clean)}


if __name__ == "__main__":
    import json
    print(json.dumps(servicing_report(), indent=2))
