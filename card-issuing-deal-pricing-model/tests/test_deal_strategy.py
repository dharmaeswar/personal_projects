from decimal import Decimal
import pytest
from deal_pricing.deal_strategy import Deal, Tier, business_case, approval_tier, recommendation

def deal(**kw):
    base = dict(client="Acme PSP", years=3, base_annual_volume=Decimal("100000000"),
                growth_rate=Decimal("0.10"), revenue_bps=Decimal("20"),
                tiers=(Tier(Decimal("0"), Decimal("5")), Tier(Decimal("110000000"), Decimal("8"))))
    base.update(kw); return Deal(**base)

def test_tier_selection():
    d = deal(); assert d.incentive_bps_for(Decimal("100000000")) == Decimal("5")
    assert d.incentive_bps_for(Decimal("115000000")) == Decimal("8")

def test_business_case_years_and_growth():
    rows, npv = business_case(deal())
    assert len(rows) == 3 and rows[1].volume == Decimal("110000000.00")
    assert rows[0].revenue == Decimal("200000.00") and rows[0].incentive == Decimal("50000.00")
    assert npv > 0

def test_tier_step_up_in_case():
    rows, _ = business_case(deal()); assert rows[2].incentive_bps == Decimal("8")

def test_negative_npv_renegotiate():
    d = deal(revenue_bps=Decimal("3"), tiers=(Tier(Decimal("0"), Decimal("9")),))
    assert recommendation(d)["decision"] == "renegotiate"

def test_approval_tiers():
    assert approval_tier(Decimal("50000")) == "analyst"
    assert approval_tier(Decimal("500000")) == "director"
    assert approval_tier(Decimal("5000000")) == "vp"
    assert approval_tier(Decimal("50000000")) == "executive"

def test_upfront_reduces_npv():
    _, a = business_case(deal()); _, b = business_case(deal(upfront_incentive=Decimal("100000")))
    assert a - b == Decimal("100000.00")

def test_validation():
    with pytest.raises(ValueError): deal(years=0)
    with pytest.raises(ValueError): deal(tiers=())
