import pytest
from decimal import Decimal

from sales_ops.models import Account, Opportunity, Quote, QuoteLine, WorkflowTask


def test_account_rejects_bad_segment_and_email():
    with pytest.raises(ValueError):
        Account(id="A1", name="Acme", industry="Health", state="CT",
                segment="huge", owner_email="ops@example.com")
    with pytest.raises(ValueError):
        Account(id="A1", name="Acme", industry="Health", state="CT",
                segment="smb", owner_email="not-an-email")


def test_opportunity_rejects_unknown_stage_negative_amount_bad_date():
    base = dict(id="O1", account_id="ACC-0001", name="Deal", stage="proposal",
                amount="50000", close_date="2027-03-01", owner_email="a@b.com")
    with pytest.raises(ValueError):
        Opportunity(**{**base, "stage": "dreaming"})
    with pytest.raises(ValueError):
        Opportunity(**{**base, "amount": "-5"})
    with pytest.raises(ValueError):
        Opportunity(**{**base, "close_date": "March 1"})


def test_quote_total_is_recomputed_from_lines():
    quote = Quote(id="Q1", opportunity_id="OPP-0001", lines=[
        QuoteLine(description="Licences", quantity=10, unit_price="1200.00"),
        QuoteLine(description="Onboarding", quantity=1, unit_price="5000"),
    ])
    assert quote.total == Decimal("17000.00")
    assert quote.recomputed_total() == quote.total
    # tampering with the stored total is caught by recomputation
    quote.total = Decimal("1.00")
    assert quote.recomputed_total() == Decimal("17000.00")


def test_quote_needs_a_line_and_line_needs_positive_quantity():
    with pytest.raises(ValueError):
        Quote(id="Q1", opportunity_id="OPP-0001", lines=[])
    with pytest.raises(ValueError):
        QuoteLine(description="x", quantity=0, unit_price="10")


def test_money_is_exact_not_float():
    assert QuoteLine(description="x", quantity=3, unit_price="0.10").line_total == Decimal("0.30")
    with pytest.raises(ValueError):
        QuoteLine(description="x", quantity=1, unit_price=0.1)  # floats rejected


def test_task_rejects_bad_status():
    with pytest.raises(ValueError):
        WorkflowTask(id="T1", opportunity_id="OPP-0001", kind="call",
                     title="Call", status="eventually")
