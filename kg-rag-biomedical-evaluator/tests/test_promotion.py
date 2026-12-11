import pytest

from kg_rag.promotion import build_vs_buy, promotion_gate


def _result(kg, base):
    return {"summary": {"kg_rag": kg, "text_only": base}}


GOOD = {"recall@3": 1.0, "groundedness": 1.0, "completeness": 0.958,
        "abstentions": 0}
BASE = {"recall@3": 0.917, "groundedness": 1.0, "completeness": 0.844,
        "abstentions": 0}


def test_gate_promotes_when_all_bars_pass():
    out = promotion_gate(_result(GOOD, BASE))
    assert out["verdict"] == "PROMOTE"
    assert all(c["passed"] for c in out["checks"])


def test_gate_holds_and_names_failed_check():
    weak = dict(GOOD, **{"recall@3": 0.75})
    out = promotion_gate(_result(weak, BASE))
    assert out["verdict"] == "HOLD"
    failed = [c["name"] for c in out["checks"] if not c["passed"]]
    assert any("recall@3 >=" in name for name in failed)


def test_gate_holds_when_worse_than_baseline():
    out = promotion_gate(_result(GOOD, dict(BASE, **{"recall@3": 1.0,
                                                     "completeness": 1.0})))
    # recall margin is 0.0, which still passes; drop kg recall below base
    weak = dict(GOOD, **{"recall@3": 0.95})
    out = promotion_gate(_result(weak, dict(BASE, **{"recall@3": 1.0})))
    assert out["verdict"] == "HOLD"


def test_gate_holds_on_abstentions():
    out = promotion_gate(_result(dict(GOOD, abstentions=2), BASE))
    assert out["verdict"] == "HOLD"


def test_custom_bars_are_respected():
    out = promotion_gate(_result(GOOD, BASE), bars={"completeness": 0.99})
    assert out["verdict"] == "HOLD"


SCORES = {"capability": 4, "cost": 3, "security": 5,
          "scientific_fit": 5, "workflow_readiness": 3}


def test_build_vs_buy_recommends_higher_total():
    out = build_vs_buy(SCORES, dict(SCORES, capability=2,
                                    scientific_fit=2))
    assert out["recommendation"] == "BUILD"
    assert out["build_total"] > out["buy_total"]


def test_build_vs_buy_tie_recommends_buy():
    out = build_vs_buy(SCORES, dict(SCORES))
    assert out["recommendation"] == "BUY"


def test_build_vs_buy_rejects_missing_criterion():
    with pytest.raises(ValueError):
        build_vs_buy({"capability": 4}, SCORES)


def test_build_vs_buy_rejects_out_of_range_score():
    with pytest.raises(ValueError):
        build_vs_buy(dict(SCORES, cost=9), SCORES)
