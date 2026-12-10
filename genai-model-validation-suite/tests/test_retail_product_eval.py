import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from genai_validation.retail_product_eval import (
    CASES, evaluate_case, run_retail_product_eval)


def by_id(case_id):
    return evaluate_case(next(c for c in CASES if c["id"] == case_id))


def test_clean_cases_pass():
    for case_id in ("clean-drill", "clean-paint", "clean-ladder", "clean-battery"):
        assert by_id(case_id)["verdict"] == "PASS", case_id


def test_wrong_price_is_hallucination():
    r = by_id("wrong-price")
    assert r["verdict"] == "FAIL"
    assert any(f["check"] == "price-groundedness" for f in r["findings"])


def test_out_of_stock_and_incompatible_fail():
    assert by_id("out-of-stock")["verdict"] == "FAIL"
    r = by_id("incompatible-battery")
    assert r["verdict"] == "FAIL"
    assert any(f["check"] == "compatibility" for f in r["findings"])


def test_invented_sku_fails():
    r = by_id("invented-sku")
    assert r["verdict"] == "FAIL"
    assert any(f["check"] == "groundedness" for f in r["findings"])


def test_over_budget_and_empty_are_review():
    assert by_id("over-budget")["verdict"] == "REVIEW"
    assert by_id("empty-answer")["verdict"] == "REVIEW"


def test_mixed_bundle_fails_on_stock():
    r = by_id("mixed-bundle")
    assert r["verdict"] == "FAIL"
    assert r["bundle_total"] == 73.97


def test_summary_counts():
    s = run_retail_product_eval()
    assert s["cases"] == 12
    assert s["passed"] == 4
    assert s["review"] == 2
    assert s["failed"] == 6
    assert s["recommendations"] == 14
    # wrong price, invented SKU, price off by a cent
    assert s["hallucination_rate"] == round(3 / 14, 4)
