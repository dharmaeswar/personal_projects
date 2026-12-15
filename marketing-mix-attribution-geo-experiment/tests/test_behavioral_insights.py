import pandas as pd
import pytest

from mmm_geo.behavioral_insights import (
    content_experiment, dashboard_tables, etl_quality_gate, make_customers,
    propensity_model, segment_insights, stakeholder_summary,
)


@pytest.fixture(scope="module")
def df():
    return make_customers()


def test_seeded_and_known_rule_direction(df):
    assert len(df) == 6000
    assert df.equals(make_customers())
    rates = df.groupby("segment")["converted"].mean()
    assert rates["quote_ready"] > rates["dormant"]


def test_etl_gate_quarantines_bad_rows(df):
    dirty = df.copy()
    dirty.loc[0, "sessions"] = -1
    dirty.loc[1, "customer_id"] = dirty.loc[2, "customer_id"]
    dirty.loc[3, "segment"] = "unknown"
    gate = etl_quality_gate(dirty)
    assert gate["quarantined"] >= 4
    assert len(gate["clean"]) + gate["quarantined"] == len(dirty)


def test_segment_insights_intervals(df):
    seg = segment_insights(df)
    assert len(seg) == 4
    assert (seg["ci_low"] <= seg["conversion_rate"]).all()
    assert (seg["conversion_rate"] <= seg["ci_high"]).all()
    assert seg.iloc[0]["conversion_rate"] >= seg.iloc[-1]["conversion_rate"]


def test_propensity_model_beats_chance_and_calibrates(df):
    m = propensity_model(df)
    assert m["held_out_auc"] > 0.70
    assert m["top_decile_lift"] > 1.5
    assert m["coefficients"]["quote_requests"] > 0
    assert m["coefficients"]["days_since_visit"] < 0
    calib = m["calibration"]
    assert (abs(calib["predicted"] - calib["observed"]) < 0.08).all()


def test_experiment_recovers_planted_lift():
    exp = content_experiment()
    assert exp["lift_pp"] == pytest.approx(4.0, abs=2.5)
    assert exp["p_value"] < 0.05
    assert exp["decision"] == "SHIP"


def test_dashboard_reconciles(df):
    tables = dashboard_tables(df)
    assert tables["reconciled_to_source"] is True
    assert tables["weekly_channel"]["customers"].sum() == len(df)


def test_summary_uses_computed_numbers(df):
    lines = stakeholder_summary(df)
    assert len(lines) == 2
    assert "%" in lines[0] and "SHIP" in lines[1] or "HOLD" in lines[1]
