from genai_pipeline import genai


def _claim():
    return {"claim_id": "C0001", "policy_id": "P0001", "product": "STD",
            "diagnosis_group": "Injury", "amount": 1234.50,
            "duration_days": 30, "status": "approved",
            "premium_collected": 9876.54}


def test_explanation_cites_only_source_numbers():
    claim = _claim()
    text = genai.generate_explanation(claim)
    check = genai.groundedness_check(text, genai.claim_facts(claim))
    assert check["grounded"] is True
    assert check["unsupported_numbers"] == []


def test_groundedness_flags_invented_number():
    facts = genai.claim_facts(_claim())
    check = genai.groundedness_check(
        "Claim C0001 was approved for $99999.99 after 30 days.", facts)
    assert check["grounded"] is False
    assert "99999.99" in check["unsupported_numbers"]


def test_summarize_claims_all_grounded(mart_rows):
    results = genai.summarize_claims(mart_rows)
    assert len(results) == 180
    assert all(r["grounded"] for r in results)
    assert results[0]["explanation"].startswith("Claim C0001")
