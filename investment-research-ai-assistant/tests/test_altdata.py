from research_assistant.altdata import (
    AltDataPoint, agentic_workflow, altdata_report, anomaly_flags,
    clean_panel, dashboard, seeded_panel,
)


def test_clean_removes_duplicate_and_counts_missing():
    cleaned, q = clean_panel(seeded_panel())
    assert q["duplicates_removed"] == 1
    assert q["rows_with_missing"] == 1
    assert q["output_rows"] == 36
    assert len(cleaned) == 36


def test_planted_spike_flagged():
    cleaned, _ = clean_panel(seeded_panel())
    flags = anomaly_flags(cleaned)
    assert any(f["ticker"] == "CCC" and f["week"] == 5 and f["metric"] == "web_traffic"
               for f in flags)


def test_dashboard_momentum_aaa_positive():
    rows = {d["ticker"]: d for d in dashboard(seeded_panel())}
    assert rows["AAA"]["app_momentum_pct"] > 40
    assert rows["AAA"]["weeks"] == 12


def test_workflow_never_auto_trades_and_triages_spike():
    steps = agentic_workflow([{"ticker": "CCC", "week": 5, "metric": "web_traffic",
                               "pct_change": 3.0, "z": 3.1}])
    assert steps[0]["auto_trade"] is False
    assert "verify" in steps[0]["next_step"]


def test_flat_series_no_flags():
    rows = [AltDataPoint("ZZZ", w, 100.0, 200.0) for w in range(1, 13)]
    assert anomaly_flags(rows) == []


def test_report_shape_and_determinism():
    assert altdata_report() == altdata_report()
    r = altdata_report()
    assert set(r) == {"quality", "anomalies", "dashboard", "workflow"}
