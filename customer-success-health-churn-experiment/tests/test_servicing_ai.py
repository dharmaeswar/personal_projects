from customer_success.servicing_ai import (
    INTENTS, classify_intent, generate_contacts, quality_gate,
    intent_evaluation, servicing_report, two_proportion_z, wilson)


def test_seeded_deterministic_and_quality_gate():
    raw = generate_contacts()
    assert raw == generate_contacts()
    clean, rejected = quality_gate(raw)
    assert len(raw) == 6003 and len(clean) == 6000
    assert rejected == {"duplicate_contact_id": 2,
                        "missing_or_invalid_field": 1}


def test_intent_classifier():
    assert classify_intent("please dispute this charge") == "dispute_charge"
    assert classify_intent("hello there") == "unknown"
    clean, _ = quality_gate(generate_contacts())
    ev = intent_evaluation(clean)
    assert ev["accuracy"] == 1.0
    assert set(ev["per_intent_recall"]) == set(INTENTS)


def test_wilson_and_z():
    lo, hi = wilson(50, 100)
    assert lo < 0.5 < hi
    z, p = two_proportion_z(60, 100, 40, 100)
    assert z > 0 and p < 0.01


def test_report_assistant_lift_and_guardrails():
    rep = servicing_report()
    assert rep["clean_rows"] == 6000
    assert rep["arms"]["resolution_lift"] > 0.03
    assert rep["arms"]["resolution_p"] < 0.001
    assert rep["arms"]["assistant"]["mean_handle_minutes"] < \
        rep["arms"]["human"]["mean_handle_minutes"]
    assert rep["by_intent"]["rewards_balance"]["lift"] > 0.05
    for intent in ("fraud_alert", "dispute_charge"):
        assert rep["by_intent"][intent]["recommendation"] == "route_to_human"
