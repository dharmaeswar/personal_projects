"""Tests for core advertising datasets (dimensional model + gates)."""

from ads_etl.core_datasets import (
    CATALOG,
    build_dim_campaign,
    build_fact_daily,
    check_fact_completeness,
    check_fact_uniqueness,
    detect_metric_anomalies,
    run_demo,
    validate_parity,
)
from ads_etl.data import generate_all
from ads_etl.pipeline import build_silver, connect, load_bronze


def _silver():
    data = generate_all()
    conn = connect(":memory:")
    load_bronze(conn, data["campaigns"], data["ads"], data["events"])
    silver, _q, _l = build_silver(conn, data["events"], data["ads"], data["campaigns"])
    return data, silver


def test_dim_campaign_one_row_per_campaign():
    data, _ = _silver()
    dim = build_dim_campaign(data["campaigns"] + data["campaigns"])
    assert len(dim) == 12
    assert all(r["campaign_key"].startswith("ck_") for r in dim)


def test_fact_grain_and_ctr():
    _data, silver = _silver()
    facts = build_fact_daily(silver)
    assert check_fact_uniqueness(facts) == []
    assert sum(r["impressions"] for r in facts) == sum(e["impressions"] for e in silver)
    for r in facts:
        if r["impressions"]:
            assert abs(r["ctr"] - r["clicks"] / r["impressions"]) < 1e-6


def test_completeness_gate_flags_missing_day():
    facts = build_fact_daily([
        {"event_ts": "2026-10-01T00:00:00", "campaign_id": "C001",
         "impressions": 10, "clicks": 1, "spend_usd": 2.0},
    ])
    missing = check_fact_completeness(facts, ["2026-10-01", "2026-10-02"], ["C001"])
    assert missing == ["missing C001 on 2026-10-02"]


def test_uniqueness_gate_flags_duplicate_grain():
    row = {"date_key": "20261001", "campaign_key": "ck_c001"}
    assert check_fact_uniqueness([row, dict(row)])


def test_anomaly_gate_flags_spike_only():
    facts = [
        {"campaign_id": "C001", "date_key": f"202610{day:02d}",
         "spend_usd": spend}
        for day, spend in enumerate(
            [100.0, 102.0, 98.0, 101.0, 99.0, 100.0, 103.0, 900.0], start=1)
    ]
    anomalies = detect_metric_anomalies(facts)
    assert [a["date_key"] for a in anomalies] == ["20261008"]


def test_parity_ok_and_mismatch():
    _data, silver = _silver()
    facts = build_fact_daily(silver)
    assert validate_parity(facts, build_fact_daily(silver))["parity_ok"]
    broken = [dict(r) for r in facts]
    broken[0]["spend_usd"] += 50.0
    result = validate_parity(facts, broken)
    assert not result["parity_ok"]
    assert result["mismatches"][0]["measure"] == "spend_usd"


def test_catalog_documents_both_tables_and_demo_runs():
    assert set(CATALOG) == {"dim_campaign", "fact_daily_campaign_metrics"}
    assert "parity: OK" in run_demo()
