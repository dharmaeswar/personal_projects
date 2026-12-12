from risk_reporting.counterparty import *

def setup():
    return generate()

def test_generation_deterministic():
    assert generate()==generate()
    cps,trades=setup(); assert len(cps)==24 and len(trades)==242

def test_validation_catches_planted_defects():
    cps,trades=setup(); issues=validate(cps,trades)
    msgs={m for _,m in issues}
    assert "duplicate trade_id" in msgs and "unknown counterparty" in msgs
    assert "missing credit group" in msgs and "non-positive notional" in msgs

def test_clean_drops_defects():
    cps,trades=setup(); good=clean(cps,trades)
    assert len(good)==240 and all(t["counterparty"]!="CP-UNKNOWN" for t in good)

def test_exposure_floored_at_zero():
    cps,trades=setup(); exp=exposure(clean(cps,trades))
    assert all(a["exposure"]>=0 for a in exp.values())
    assert sum(a["trades"] for a in exp.values())==240

def test_aggregation_keys():
    cps,trades=setup(); good=clean(cps,trades)
    assert set(aggregate(good,"sector")) <= set(SECTORS)
    assert set(aggregate(good,"product")) <= set(PRODUCTS)
    assert len(aggregate(good,"credit_group"))==8

def test_internal_rating_bands():
    strong={"leverage":3,"liquidity_ratio":2.0,"external_rating":"A"}
    weak={"leverage":13,"liquidity_ratio":0.8,"external_rating":"B"}
    assert internal_rating(strong)=="1-Strong"
    assert internal_rating(weak)=="6-Substandard"

def test_report_and_csv():
    cps,trades=setup(); r=daily_report(cps,trades)
    assert "Daily Counterparty" in r and "Validation issues" in r
    rows=csv_rows(cps,trades); assert rows[0][0]=="counterparty" and len(rows)>10
