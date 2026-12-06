"""Tests for the LTC fraud-pattern detection module (genai_pipeline/fraud)."""

from genai_pipeline import fraud


def _scan():
    claims = fraud.generate_ltc_claims()
    return claims, fraud.scan(claims)


def test_corpus_is_deterministic():
    first = fraud.generate_ltc_claims()
    second = fraud.generate_ltc_claims()
    assert first == second


def test_corpus_counts():
    claims = fraud.generate_ltc_claims()
    assert len(claims) == 124
    assert sum(1 for c in claims if c["is_fraud"]) == 12


def test_duplicate_fraud_claim_is_flagged():
    claims, scanned = _scan()
    by_id = {r["claim_id"]: r for r in scanned["results"]}
    dup = next(c for c in claims if c["fraud_pattern"] == "duplicate")
    result = by_id[dup["claim_id"]]
    assert result["features"]["duplicate"] is True
    assert result["predicted_fraud"] is True


def test_elimination_fraud_claim_is_flagged():
    claims, scanned = _scan()
    by_id = {r["claim_id"]: r for r in scanned["results"]}
    elim = next(c for c in claims if c["fraud_pattern"] == "elimination")
    result = by_id[elim["claim_id"]]
    assert result["features"]["elimination_violation"] is True
    assert result["predicted_fraud"] is True


def test_cap_fraud_claim_is_flagged_and_anomalous():
    claims, scanned = _scan()
    by_id = {r["claim_id"]: r for r in scanned["results"]}
    cap = next(c for c in claims if c["fraud_pattern"] == "cap")
    result = by_id[cap["claim_id"]]
    assert result["features"]["amount_over_cap"] > 0
    assert result["predicted_fraud"] is True
    assert result["anomaly"] is True


def test_benefit_period_fraud_claim_is_flagged():
    claims, scanned = _scan()
    by_id = {r["claim_id"]: r for r in scanned["results"]}
    period = next(c for c in claims
                  if c["fraud_pattern"] == "benefit_period")
    result = by_id[period["claim_id"]]
    assert result["features"]["benefit_period_exceeded"] is True
    assert result["predicted_fraud"] is True


def test_classifier_catches_all_seeded_fraud():
    _, scanned = _scan()
    summary = scanned["summary"]
    assert summary["false_negatives"] == 0
    assert summary["recall"] == 1.0
    assert summary["precision"] >= 0.6
    assert summary["f1"] >= 0.7


def test_extreme_amount_is_anomalous():
    claims = fraud.generate_ltc_claims()
    extreme = dict(claims[0])
    extreme["claim_id"] = "L9999"
    extreme["claim_amount"] = 99999.00
    claims.append(extreme)
    scanned = fraud.scan(claims)
    result = next(r for r in scanned["results"]
                  if r["claim_id"] == "L9999")
    assert result["anomaly"] is True
    assert result["predicted_fraud"] is True


def test_flagged_explanation_is_grounded_and_cited():
    run = fraud.run_fraud_scan()
    explanation = run["explanation"]
    assert explanation is not None
    assert explanation["grounded"] is True
    assert explanation["unsupported_numbers"] == []
    assert explanation["citations"]
    guide_ids = {d["doc_id"] for d in fraud.FRAUD_GUIDE_DOCS}
    assert set(explanation["citations"]) <= guide_ids


def test_clean_claims_mostly_clear():
    _, scanned = _scan()
    clean = [r for r in scanned["results"] if not r["is_fraud"]]
    flagged_clean = [r for r in clean if r["predicted_fraud"]]
    # Only the provider-burst cluster members are flagged for review.
    assert len(flagged_clean) <= 8
