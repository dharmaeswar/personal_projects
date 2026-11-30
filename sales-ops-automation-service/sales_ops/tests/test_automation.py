from decimal import Decimal

from sales_ops.automation import (
    draft_next_best_action,
    draft_quote_summary,
    validate_ai_output,
)
from sales_ops.crm import CrmStore


def _setup(stage="negotiation", amount="150000", close_date="2099-01-01"):
    store = CrmStore()
    acc = store.create_account(name="Acme Health", industry="Health benefits",
                               state="CT", segment="enterprise",
                               owner_email="ops@example.com")
    opp = store.create_opportunity(account_id=acc.id, name="Acme renewal",
                                   stage=stage, amount=amount,
                                   close_date=close_date,
                                   owner_email="ops@example.com")
    return store, acc, opp


def test_urgent_negotiation_gets_high_priority_action():
    _, acc, opp = _setup(close_date="2026-12-05")
    draft = draft_next_best_action(opp, acc)
    assert draft["priority"] == "high"
    assert "quote" in draft["recommended_action"]
    ok, issues = validate_ai_output(draft, opportunity=opp)
    assert ok and issues == []


def test_large_proposal_gets_executive_review():
    _, acc, opp = _setup(stage="proposal", amount="250000")
    draft = draft_next_best_action(opp, acc)
    assert draft["priority"] == "high"
    assert "executive review" in draft["recommended_action"]


def test_closed_deal_gets_no_action():
    _, acc, opp = _setup(stage="closed_won")
    draft = draft_next_best_action(opp, acc)
    assert draft["priority"] == "none"


def test_quote_summary_passes_validation_gate():
    store = CrmStore()
    acc = store.create_account(name="Acme", industry="H", state="CT",
                               segment="enterprise", owner_email="o@e.com")
    opp = store.create_opportunity(account_id=acc.id, name="Deal",
                                   stage="proposal", amount="12000",
                                   close_date="2027-02-01", owner_email="o@e.com")
    quote = store.create_quote(opportunity_id=opp.id, lines=[
        {"description": "Licences", "quantity": 10, "unit_price": "1200"},
    ])
    draft = draft_quote_summary(quote, opp)
    ok, issues = validate_ai_output(draft, quote=quote, opportunity=opp)
    assert ok and issues == []


def test_gate_rejects_tampered_total():
    store = CrmStore()
    acc = store.create_account(name="Acme", industry="H", state="CT",
                               segment="enterprise", owner_email="o@e.com")
    opp2 = store.create_opportunity(account_id=acc.id, name="Deal",
                                    stage="proposal", amount="12000",
                                    close_date="2027-02-01", owner_email="o@e.com")
    quote = store.create_quote(opportunity_id=opp2.id, lines=[
        {"description": "Licences", "quantity": 2, "unit_price": "500"},
    ])
    draft = draft_quote_summary(quote, opp2)
    draft["stated_total"] = "999999"  # tampered: gate must catch it
    ok, issues = validate_ai_output(draft, quote=quote, opportunity=opp2)
    assert not ok
    assert any("does not match" in i for i in issues)


def test_gate_rejects_wrong_stage_and_missing_field():
    _, acc, opp = _setup(stage="proposal")
    draft = draft_next_best_action(opp, acc)
    draft["stage"] = "negotiation"
    ok, issues = validate_ai_output(draft, opportunity=opp)
    assert not ok and any("stage" in i for i in issues)
    del draft["recommended_action"]
    ok, issues = validate_ai_output(draft, opportunity=opp)
    assert not ok and any("missing required field" in i for i in issues)
