"""Tests for planogram-generation evaluation (planogram_eval)."""
from genai_validation.planogram_eval import (
    ASSORTMENT,
    BY_SKU,
    CONFIDENCE_FLOOR,
    SHELF_WIDTH_IN,
    PlanogramCandidate,
    evaluate_proposal,
    run_planogram_eval,
    shelf_usage,
)

CANDIDATE = PlanogramCandidate()


def _clean():
    draft = CANDIDATE.generate(seed=0)
    return draft["proposal"], draft["confidence"]


def test_assortment_covers_three_categories():
    categories = {item["category"] for item in ASSORTMENT}
    assert categories == {"Cereal", "Snacks", "Beverages"}
    assert len(ASSORTMENT) == 12
    assert all(item["min_facings"] <= item["max_facings"]
               for item in ASSORTMENT)


def test_clean_proposal_passes_with_no_findings():
    proposal, confidence = _clean()
    result = evaluate_proposal(proposal, confidence)
    assert result["verdict"] == "PASS"
    assert result["findings"] == []
    assert result["human_review"] is False
    assert result["shelf_usage_in"] <= SHELF_WIDTH_IN


def test_invented_sku_is_a_hallucination_and_fails():
    draft = CANDIDATE.generate(seed=1)
    result = evaluate_proposal(draft["proposal"], draft["confidence"])
    assert result["verdict"] == "FAIL"
    assert result["invented_skus"] == ["SKU-999"]
    assert any(f["check"] == "groundedness" for f in result["findings"])
    assert result["human_review"] is True


def test_capacity_breach_fails_without_facing_violation():
    draft = CANDIDATE.generate(seed=2)
    result = evaluate_proposal(draft["proposal"], draft["confidence"])
    assert result["verdict"] == "FAIL"
    assert result["capacity_breach"] is True
    assert result["shelf_usage_in"] > SHELF_WIDTH_IN
    assert result["facing_violations"] == []


def test_facings_below_minimum_fail():
    draft = CANDIDATE.generate(seed=3)
    result = evaluate_proposal(draft["proposal"], draft["confidence"])
    assert result["verdict"] == "FAIL"
    assert result["facing_violations"] == ["CER-101"]


def test_conflicting_brands_adjacent_go_to_human_review():
    draft = CANDIDATE.generate(seed=4)
    result = evaluate_proposal(draft["proposal"], draft["confidence"])
    assert result["verdict"] == "REVIEW"
    assert result["adjacency_violations"] == [("CER-102", "CER-103")]
    assert result["human_review"] is True


def test_low_confidence_clean_layout_goes_to_human_review():
    draft = CANDIDATE.generate(seed=5)
    result = evaluate_proposal(draft["proposal"], draft["confidence"])
    assert result["verdict"] == "REVIEW"
    assert result["low_confidence"] is True
    assert draft["confidence"] < CONFIDENCE_FLOOR
    assert result["findings"] and all(
        f["check"] == "confidence" for f in result["findings"])


def test_missing_category_is_flagged():
    proposal, confidence = _clean()
    beverages_only = [p for p in proposal
                      if BY_SKU[p["sku"]]["category"] == "Beverages"]
    result = evaluate_proposal(beverages_only, confidence)
    assert result["verdict"] == "REVIEW"
    assert set(result["missing_categories"]) == {"Cereal", "Snacks"}


def test_shelf_usage_ignores_unknown_skus():
    proposal, _ = _clean()
    usage = shelf_usage(proposal)
    usage_with_invented = shelf_usage(
        proposal + [{"sku": "SKU-999", "facings": 5}])
    assert usage_with_invented == usage


def test_run_aggregates_all_seeds():
    results = run_planogram_eval(CANDIDATE)
    assert results["proposals"] == 6
    assert results["passed"] == 1
    assert results["review"] == 2
    assert results["failed"] == 3
    assert results["hallucination_rate"] == round(1 / 6, 4)
    assert results["capacity_breach_rate"] == round(1 / 6, 4)
    assert results["human_review_queue"] == 5
    assert [r["seed"] for r in results["results"]] == [0, 1, 2, 3, 4, 5]
