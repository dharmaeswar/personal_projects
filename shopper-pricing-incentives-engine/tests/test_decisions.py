from decimal import Decimal
from shopper_pricing.decisions import DecisionStore, make_decision, decision_id


def test_same_inputs_same_decision_id():
    assert decision_id("O1", 5, 4, Decimal("2.00")) == decision_id("O1", 5, 4, Decimal("2.00"))


def test_replay_returns_stored_result_not_new_pay():
    store = DecisionStore()
    did1, pay1, replayed1 = make_decision(store, "O1", 5, 4, Decimal("2.00"))
    did2, pay2, replayed2 = make_decision(store, "O1", 5, 4, Decimal("2.00"))
    assert did1 == did2
    assert replayed1 is False and replayed2 is True
    assert pay1 is pay2
    assert len(store) == 1


def test_changed_inputs_new_decision():
    store = DecisionStore()
    make_decision(store, "O1", 5, 4, Decimal("2.00"))
    _, _, replayed = make_decision(store, "O1", 5, 4, Decimal("4.00"))
    assert replayed is False
    assert len(store) == 2


def test_demo_end_to_end():
    from shopper_pricing.__main__ import run_demo
    result = run_demo(seed=42)
    assert len(result["orders"]) == 12
    assert len(result["zones"]) == 5
    assert Decimal(result["budget_spent"]) <= Decimal(result["budget_cap"])
    assert all(Decimal(o["pay"]) >= Decimal("7.00") for o in result["orders"])
