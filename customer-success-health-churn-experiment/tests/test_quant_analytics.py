from customer_success.quant_analytics import (
    customer_panel, clean_panel, segment_kpis, propensity_scores,
    propensity_deciles, ab_readout, matched_pair_readout, sql_rollup,
    quant_report)

def test_panel_deterministic():
    assert customer_panel(42, 100) == customer_panel(42, 100)

def test_clean_rejects_bad_rows():
    rows = customer_panel(42, 50)
    rows.append(dict(rows[0])); rows.append({**rows[1], "customer_id": 9999, "txns": -1})
    clean, rejected = clean_panel(rows)
    assert len(clean) == 50 and len(rejected) == 2

def test_segment_kpis_cover_all():
    k = segment_kpis(customer_panel(42, 4000))
    assert set(k) == {"mass", "affluent", "small_business", "student"}
    assert sum(v["customers"] for v in k.values()) == 4000

def test_propensity_in_range():
    s = propensity_scores(customer_panel(42, 500))
    assert all(0 < x["propensity"] < 1 for x in s)

def test_deciles_rise():
    d = propensity_deciles(propensity_scores(customer_panel(42, 6000)))
    assert len(d) == 10 and d[-1] > d[0]

def test_ab_recovers_planted_lift():
    r = ab_readout(customer_panel(42, 6000))
    assert 2 < r["lift_points"] < 10 and r["ship"] is True

def test_matched_pair_positive():
    m = matched_pair_readout(propensity_scores(customer_panel(42, 2000)))
    assert m["pairs"] > 800 and m["matched_lift_points"] > 0

def test_rollup_reconciles_and_report():
    rows = customer_panel(42, 1000)
    assert sum(v["customers"] for v in sql_rollup(rows).values()) == 1000
    rep = quant_report()
    assert rep["customers"] == 6000 and rep["ab"]["ship"] is True
