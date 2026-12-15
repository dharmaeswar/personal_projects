import pytest
from investment_analysis.private_equity import Fund, fund_irr, portfolio_summary, pacing_gap, sample_funds

def test_multiples():
    f=sample_funds()[0]
    assert f.paid_in==75 and f.unfunded==25
    assert f.dpi==pytest.approx(28/75)
    assert f.tvpi==pytest.approx(90/75)
    assert f.rvpi==pytest.approx(62/75)
def test_irr_positive_for_profitable_fund():
    assert fund_irr(sample_funds()[0])>0
def test_summary_reconciles():
    s=portfolio_summary(sample_funds())
    assert s["commitment"]==200 and s["paid_in"]==160 and s["unfunded"]==40
    assert s["tvpi"]==pytest.approx((48+133)/160)
    assert s["watchlist"]==["Gamma Special Situations"]
def test_watchlist_flags_below_cost():
    weak=Fund("Weak","Buyout",50,(40,),(5,),30)
    assert portfolio_summary([weak])["watchlist"]==["Weak"]
def test_pacing_gap():
    p=pacing_gap(133,180,25,18,3)
    assert p["projected_nav"]==154 and p["gap_to_target"]==26
def test_strategy_nav_split():
    s=portfolio_summary(sample_funds())
    assert s["nav_by_strategy"]=={"Buyout":62,"Growth":45,"Special Situations":26}
