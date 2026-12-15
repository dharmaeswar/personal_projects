import pytest
from fi_trading.corporate_bond_tca import BondTrade, shortfall_bps, liquidity_score, tca_summary, venue_ranking, seeded_trades

def mk(side="BUY", exec_price=100.10, mid=100.0):
    return BondTrade("X","A",side,1,exec_price,mid,"V","ELECTRONIC",1.0,2,20)

def test_buy_shortfall_positive_when_paying_up():
    assert shortfall_bps(mk()) == pytest.approx(10.0)
def test_sell_shortfall_positive_when_selling_down():
    assert shortfall_bps(mk("SELL", 99.90)) == pytest.approx(10.0)
def test_price_improvement_negative():
    assert shortfall_bps(mk("BUY", 99.95)) < 0
def test_bad_mid_raises():
    with pytest.raises(ValueError): shortfall_bps(mk(mid=0))
def test_liquidity_bounds_and_order():
    liquid = BondTrade("X","AA","BUY",1,100,100,"V","ELECTRONIC",2.0,0,0)
    illiquid = BondTrade("Y","B","BUY",1,100,100,"V","VOICE",0.1,10,100)
    assert liquidity_score(liquid) == 100.0
    assert liquidity_score(illiquid) < 5
def test_summary_groups():
    s = tca_summary(seeded_trades())
    assert s["trades"] == 6
    assert set(s["by_channel"]) == {"VOICE","ELECTRONIC"}
    assert s["by_rating"]["BB"]["trades"] == 2
def test_venue_ranking_sorted():
    r = venue_ranking(seeded_trades())
    assert r[0][1]["mean_shortfall_bps"] <= r[-1][1]["mean_shortfall_bps"]
def test_empty_raises():
    with pytest.raises(ValueError): tca_summary([])
