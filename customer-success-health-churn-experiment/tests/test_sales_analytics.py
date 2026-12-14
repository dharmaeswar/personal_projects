import pytest
from customer_success.sales_analytics import (merchant_funnel, funnel_rates,
    opportunity_size, rank_opportunities, sales_test_readout, okr_tracking, sql_style_rollup)

def test_funnel_deterministic_and_sized():
    a, b = merchant_funnel(), merchant_funnel()
    assert a == b and len(a) == 4000
    assert all(not r["adopted"] or r["signed"] for r in a)

def test_funnel_rates_bounds():
    for r in funnel_rates(merchant_funnel()).values():
        assert r["accounts"] == 1000
        assert all(0 <= r[k] <= 1 for k in ("contact_rate","meeting_rate","sign_rate","adoption_rate"))

def test_opportunity_math():
    o = opportunity_size(1000, .1, 500, 40)
    assert o["incremental_accounts"] == 100 and o["gain"] == 600000 and o["net"] == 560000

def test_opportunity_rejects_bad():
    with pytest.raises(ValueError): opportunity_size(10, 1.5, 100, 10)

def test_rank_opportunities_sorted():
    r = rank_opportunities(merchant_funnel())
    assert len(r) == 4 and [x["net"] for x in r] == sorted((x["net"] for x in r), reverse=True)

def test_sales_test_ship_and_no_ship():
    assert sales_test_readout(310,1000,365,1000)["ship"] is True
    assert sales_test_readout(310,1000,312,1000)["ship"] is False

def test_okr_tracking():
    o = okr_tracking({"signs":100,"adoption":50},{"signs":95,"adoption":30})
    assert o["signs"]["status"]=="on_track" and o["adoption"]["status"]=="at_risk"

def test_sql_rollup_reconciles():
    rows = merchant_funnel(); roll = sql_style_rollup(rows)
    assert sum(v["adopted"] for v in roll.values()) == sum(r["adopted"] for r in rows)
    assert abs(sum(v["value"] for v in roll.values()) - sum(r["monthly_value"] for r in rows)) < .01
