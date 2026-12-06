"""Long-term care (LTC) fraud-pattern detection.

Adds the fraud-detection surface from the Manulife / John Hancock
Associate Data Scientist, AI (Long-Term Care) posting to the pipeline:
a synthetic LTC claims corpus, a classification model for fraud risk,
anomaly detection on claim amounts, and a RAG explanation of each
flagged claim that is groundedness-checked before it is shown.

Everything is deterministic, offline and standard-library only. The
classifier is a weighted score with a sigmoid — a transparent stand-in
for the logistic regression / gradient-boosted model a production
deployment would train on labelled claims; the anomaly detector is a
z-score within each care setting. A real deployment wires the same
interfaces to Databricks, MLflow and Azure AI services; nothing here
is production traffic and no claim about any real insurer's systems
is made.
"""

import math
import random

SEED = 42

CARE_SETTINGS = ["home care", "assisted living", "nursing facility"]
PROVIDERS = [f"PRV-{i:03d}" for i in range(1, 13)]

# Monthly benefit caps by care setting (synthetic, seeded).
BENEFIT_CAP = {"home care": 4500.0, "assisted living": 6500.0,
               "nursing facility": 9500.0}
BENEFIT_PERIOD_MONTHS = {"home care": 36, "assisted living": 48,
                         "nursing facility": 60}
ELIMINATION_DAYS = {"home care": 30, "assisted living": 60,
                    "nursing facility": 90}

# Fraud-guide documents the RAG explanation retrieves from. Doc ids
# carry no digits so the groundedness check never trips on an id.
FRAUD_GUIDE_DOCS = [
    {"doc_id": "GUIDE-LTC-DUP",
     "title": "Duplicate billing rule",
     "text": "A duplicate billing claim repeats the same provider, service "
             "date and amount as an earlier claim on the same policy. "
             "Duplicate billing is a fraud pattern and the second claim "
             "is flagged for review."},
    {"doc_id": "GUIDE-LTC-ELIM",
     "title": "Elimination period rule",
     "text": "No benefit is payable before the elimination period ends. "
             "A claim filed while days since onset are fewer than the "
             "elimination days is a fraud pattern and is flagged."},
    {"doc_id": "GUIDE-LTC-CAP",
     "title": "Monthly benefit cap rule",
     "text": "A claim amount above the monthly benefit cap for the care "
             "setting is a fraud pattern. Amounts above the cap are "
             "flagged for review."},
    {"doc_id": "GUIDE-LTC-PERIOD",
     "title": "Benefit period rule",
     "text": "Benefits stop when benefit months used pass the benefit "
             "period months for the policy. Claims after the benefit "
             "period ends are flagged for review."},
    {"doc_id": "GUIDE-LTC-PROVIDER",
     "title": "Provider burst rule",
     "text": "A provider filing many claims in one month is a fraud "
             "pattern. A provider burst is flagged for review."},
]

# Classifier weights (transparent stand-in for a trained model).
INTERCEPT = -1.0
WEIGHTS = {
    "duplicate": 2.5,
    "elimination_violation": 2.0,
    "benefit_period_exceeded": 2.0,
    "provider_burst": 1.5,
    "amount_over_cap": 2.0,
    "amount_zscore": 1.0,
}
THRESHOLD = 0.5
ANOMALY_Z = 2.5
BURST_MIN = 6


def _sigmoid(score):
    return 1.0 / (1.0 + math.exp(-score))


def generate_ltc_claims(seed=SEED, n_clean=108, n_fraud=12):
    """Generate a synthetic LTC claims corpus with seeded fraud labels.

    Clean claims stay inside the benefit cap, past the elimination
    period and inside the benefit period. Each seeded fraud claim
    breaks exactly one rule so the label is known and the classifier
    can be scored against it. Returns a list of claim dicts.
    """
    rng = random.Random(seed)
    claims = []
    fraud_patterns = ["duplicate", "elimination", "cap",
                      "benefit_period", "provider_burst"]

    def _base_claim(idx, setting):
        return {
            "claim_id": f"L{idx:04d}",
            "policy_id": f"LP{(idx % 40) + 1:04d}",
            "claimant_age": rng.randint(68, 94),
            "care_setting": setting,
            "monthly_benefit": BENEFIT_CAP[setting],
            "benefit_period_months": BENEFIT_PERIOD_MONTHS[setting],
            "elimination_days": ELIMINATION_DAYS[setting],
            "provider_id": PROVIDERS[rng.randrange(len(PROVIDERS))],
            "service_month": f"2025-{rng.randint(1, 12):02d}",
            "service_day": rng.randint(1, 28),
            "is_fraud": False,
            "fraud_pattern": None,
        }

    for i in range(1, n_clean + 1):
        setting = CARE_SETTINGS[(i - 1) % len(CARE_SETTINGS)]
        claim = _base_claim(i, setting)
        claim["days_since_onset"] = (
            claim["elimination_days"] + rng.randint(5, 400))
        claim["benefit_months_used"] = rng.randint(
            1, claim["benefit_period_months"])
        claim["claim_amount"] = round(
            claim["monthly_benefit"] * rng.uniform(0.6, 1.0), 2)
        claims.append(claim)

    # Seeded fraud claims, one broken rule each.
    for j in range(n_fraud):
        idx = n_clean + j + 1
        pattern = fraud_patterns[j % len(fraud_patterns)]
        setting = CARE_SETTINGS[j % len(CARE_SETTINGS)]
        claim = _base_claim(idx, setting)
        claim["is_fraud"] = True
        claim["fraud_pattern"] = pattern
        claim["days_since_onset"] = (
            claim["elimination_days"] + rng.randint(5, 400))
        claim["benefit_months_used"] = rng.randint(
            1, claim["benefit_period_months"])
        claim["claim_amount"] = round(
            claim["monthly_benefit"] * rng.uniform(0.6, 1.0), 2)
        if pattern == "duplicate" and claims:
            victim = claims[(j * 7) % len(claims)]
            claim["provider_id"] = victim["provider_id"]
            claim["service_month"] = victim["service_month"]
            claim["service_day"] = victim["service_day"]
            claim["claim_amount"] = victim["claim_amount"]
            claim["policy_id"] = victim["policy_id"]
        elif pattern == "elimination":
            claim["days_since_onset"] = max(
                1, claim["elimination_days"] - rng.randint(5, 20))
        elif pattern == "cap":
            claim["claim_amount"] = round(
                claim["monthly_benefit"] * rng.uniform(1.6, 2.4), 2)
        elif pattern == "benefit_period":
            claim["benefit_months_used"] = (
                claim["benefit_period_months"] + rng.randint(1, 12))
        elif pattern == "provider_burst":
            claim["provider_id"] = "PRV-001"
            claim["service_month"] = "2025-06"
        claims.append(claim)

    # The burst pattern needs several claims from one provider in one
    # month, so pad the burst with clean-looking claims from PRV-001.
    burst_extra = 0
    for claim in claims:
        if (claim["fraud_pattern"] == "provider_burst"
                and claim["provider_id"] == "PRV-001"):
            burst_extra += 1
    for k in range(max(0, BURST_MIN - burst_extra)):
        idx = n_clean + n_fraud + k + 1
        claim = _base_claim(idx, "home care")
        claim["provider_id"] = "PRV-001"
        claim["service_month"] = "2025-06"
        claim["days_since_onset"] = (
            claim["elimination_days"] + rng.randint(5, 400))
        claim["benefit_months_used"] = rng.randint(
            1, claim["benefit_period_months"])
        claim["claim_amount"] = round(
            claim["monthly_benefit"] * rng.uniform(0.6, 1.0), 2)
        claims.append(claim)
    return claims


def _provider_month_counts(claims):
    counts = {}
    for claim in claims:
        key = (claim["provider_id"], claim["service_month"])
        counts[key] = counts.get(key, 0) + 1
    return counts


def _setting_amount_stats(claims):
    stats = {}
    for setting in CARE_SETTINGS:
        amounts = [c["claim_amount"] for c in claims
                   if c["care_setting"] == setting]
        if not amounts:
            continue
        mean = sum(amounts) / len(amounts)
        var = sum((a - mean) ** 2 for a in amounts) / len(amounts)
        stats[setting] = {"mean": mean, "std": math.sqrt(var) or 1.0}
    return stats


def extract_features(claim, claims, provider_counts, amount_stats):
    """Rule-based fraud features for one claim, given corpus context."""
    # A claim is a duplicate only when an EARLIER claim (lower id)
    # already carries the same policy, provider, service date and
    # amount — the first occurrence is the original, the repeat is
    # the fraud pattern, so the victim is never flagged for it.
    duplicate = any(
        other is not claim
        and other["claim_id"] < claim["claim_id"]
        and other["policy_id"] == claim["policy_id"]
        and other["provider_id"] == claim["provider_id"]
        and other["service_month"] == claim["service_month"]
        and other["service_day"] == claim["service_day"]
        and other["claim_amount"] == claim["claim_amount"]
        for other in claims)
    elimination = claim["days_since_onset"] < claim["elimination_days"]
    period = (claim["benefit_months_used"]
              > claim["benefit_period_months"])
    burst = provider_counts.get(
        (claim["provider_id"], claim["service_month"]), 0) >= BURST_MIN
    amount_ratio = claim["claim_amount"] / claim["monthly_benefit"]
    over_cap = max(0.0, amount_ratio - 1.0)
    stats = amount_stats.get(claim["care_setting"])
    zscore = 0.0
    if stats:
        zscore = ((claim["claim_amount"] - stats["mean"]) / stats["std"])
    return {
        "duplicate": duplicate,
        "elimination_violation": elimination,
        "benefit_period_exceeded": period,
        "provider_burst": burst,
        "amount_over_cap": round(over_cap, 4),
        "amount_zscore": round(zscore, 4),
        "amount_ratio": round(amount_ratio, 4),
    }


def classify(features):
    """Weighted-score classifier: fraud probability + predicted label."""
    score = INTERCEPT
    score += WEIGHTS["duplicate"] * (1 if features["duplicate"] else 0)
    score += WEIGHTS["elimination_violation"] * (
        1 if features["elimination_violation"] else 0)
    score += WEIGHTS["benefit_period_exceeded"] * (
        1 if features["benefit_period_exceeded"] else 0)
    score += WEIGHTS["provider_burst"] * (
        1 if features["provider_burst"] else 0)
    score += WEIGHTS["amount_over_cap"] * features["amount_over_cap"]
    score += WEIGHTS["amount_zscore"] * max(
        0.0, abs(features["amount_zscore"]) - 2.0)
    probability = _sigmoid(score)
    return {"fraud_probability": round(probability, 4),
            "predicted_fraud": probability >= THRESHOLD,
            "score": round(score, 4)}


def scan(claims):
    """Score every claim: classification + anomaly flag + metrics.

    Returns per-claim results and a summary with precision, recall
    and F1 against the seeded labels, plus the anomaly count.
    """
    provider_counts = _provider_month_counts(claims)
    amount_stats = _setting_amount_stats(claims)
    results = []
    for claim in claims:
        features = extract_features(claim, claims, provider_counts,
                                    amount_stats)
        prediction = classify(features)
        anomaly = abs(features["amount_zscore"]) >= ANOMALY_Z
        results.append({
            "claim_id": claim["claim_id"],
            "care_setting": claim["care_setting"],
            "features": features,
            "fraud_probability": prediction["fraud_probability"],
            "predicted_fraud": prediction["predicted_fraud"],
            "anomaly": anomaly,
            "is_fraud": claim["is_fraud"],
            "fraud_pattern": claim["fraud_pattern"],
        })
    tp = sum(1 for r in results if r["predicted_fraud"] and r["is_fraud"])
    fp = sum(1 for r in results
             if r["predicted_fraud"] and not r["is_fraud"])
    fn = sum(1 for r in results
             if not r["predicted_fraud"] and r["is_fraud"])
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if (precision + recall) else 0.0)
    summary = {
        "claims_scanned": len(results),
        "fraud_seeded": sum(1 for r in results if r["is_fraud"]),
        "flagged": sum(1 for r in results if r["predicted_fraud"]),
        "anomalies": sum(1 for r in results if r["anomaly"]),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }
    return {"results": results, "summary": summary}


def explain_flag(claim, features, probability):
    """RAG explanation of a flagged claim, groundedness-checked.

    Retrieves the fraud-guide docs matching the broken rules, then
    composes an explanation citing only retrieved docs and claim
    facts. Every number in the text is a value from the facts dict,
    so the groundedness check can verify each one. Returns the text,
    the cited doc ids and the grounded verdict.
    """
    from . import agentic, genai

    signals = []
    if features["duplicate"]:
        signals.append("duplicate billing")
    if features["elimination_violation"]:
        signals.append("elimination period")
    if features["benefit_period_exceeded"]:
        signals.append("benefit period")
    if features["provider_burst"]:
        signals.append("provider burst")
    if features["amount_over_cap"] > 0:
        signals.append("monthly benefit cap")
    query = "fraud pattern " + " ".join(signals) if signals else "fraud"
    hits = agentic.retrieve(query, docs=FRAUD_GUIDE_DOCS, top_k=3)
    # Cite only the retrieved docs that match a broken rule, so every
    # citation backs a signal named in the explanation.
    signal_docs = {
        "duplicate billing": "GUIDE-LTC-DUP",
        "elimination period": "GUIDE-LTC-ELIM",
        "benefit period": "GUIDE-LTC-PERIOD",
        "provider burst": "GUIDE-LTC-PROVIDER",
        "monthly benefit cap": "GUIDE-LTC-CAP",
    }
    wanted = {signal_docs[s] for s in signals}
    retrieved = {h["doc_id"] for h in hits}
    citations = sorted(wanted & retrieved) or [h["doc_id"] for h in hits]
    facts = {
        "claim_id": claim["claim_id"],
        "amount": claim["claim_amount"],
        "monthly_benefit": claim["monthly_benefit"],
        "days_since_onset": claim["days_since_onset"],
        "elimination_days": claim["elimination_days"],
        "benefit_months_used": claim["benefit_months_used"],
        "benefit_period_months": claim["benefit_period_months"],
        "fraud_probability": probability,
        "amount_zscore": features["amount_zscore"],
    }
    signal_text = ", ".join(signals) if signals else "no rule broken"
    text = (
        f"Claim {claim['claim_id']} for "
        f"{claim['claim_amount']:.2f} against a monthly benefit of "
        f"{claim['monthly_benefit']:.2f} is flagged with fraud "
        f"probability {probability:.2f}. Signals: {signal_text}. "
        f"Days since onset are {claim['days_since_onset']} against "
        f"elimination days of {claim['elimination_days']}; benefit "
        f"months used are {claim['benefit_months_used']} of "
        f"{claim['benefit_period_months']} allowed. Amount z-score "
        f"is {features['amount_zscore']:.2f}."
    )
    check = genai.groundedness_check(text, facts)
    return {"explanation": text, "citations": citations,
            "grounded": check["grounded"],
            "unsupported_numbers": check["unsupported_numbers"]}


def run_fraud_scan(seed=SEED):
    """Generate the corpus, scan it, explain the top flagged claim."""
    claims = generate_ltc_claims(seed=seed)
    scanned = scan(claims)
    flagged = [r for r in scanned["results"] if r["predicted_fraud"]]
    flagged.sort(key=lambda r: -r["fraud_probability"])
    explanation = None
    if flagged:
        top = flagged[0]
        claim = next(c for c in claims
                     if c["claim_id"] == top["claim_id"])
        explanation = explain_flag(claim, top["features"],
                                   top["fraud_probability"])
    return {"claims": claims, "scan": scanned,
            "top_flagged_claim": flagged[0] if flagged else None,
            "explanation": explanation}
