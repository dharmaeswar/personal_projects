import pandas as pd
import pytest

from fraud_validation.payments_ds import clean_payments, generate_payments
from fraud_validation.stakeholder_ds import (
    flag_anomalous_weeks,
    process_metrics,
    stakeholder_ds_report,
    stakeholder_summary,
    weekly_trend,
)


@pytest.fixture(scope="module")
def report():
    return stakeholder_ds_report(n=8_000)


def test_weekly_trend_covers_all_clean_rows():
    clean, _ = clean_payments(generate_payments(n=5_000))
    trend = weekly_trend(clean)
    assert trend["txns"].sum() == len(clean)
    assert ((trend["fraud_rate"] >= 0) & (trend["fraud_rate"] <= 1)).all()


def test_anomaly_flag_catches_spike():
    trend = pd.DataFrame({
        "week": [0, 1, 2], "txns": [1000, 1000, 1000],
        "fraud": [10, 10, 80], "fraud_rate": [0.01, 0.01, 0.08],
    })
    flags = flag_anomalous_weeks(trend)
    assert 2 in [f["week"] for f in flags]
    assert max(flags, key=lambda f: f["z"])["week"] == 2


def test_no_anomaly_on_flat_trend():
    trend = pd.DataFrame({
        "week": [0, 1], "txns": [1000, 1000],
        "fraud": [10, 11], "fraud_rate": [0.010, 0.011],
    })
    assert flag_anomalous_weeks(trend) == []


def test_process_metrics_account_for_every_row(report):
    pm = report["process"]
    assert pm["rows_in"] == pm["rows_out"] + pm["removed_total"]
    assert pm["removed_total"] == pm["removed_duplicates"] + pm["removed_invalid"]
    assert 0 < pm["clean_rate"] <= 1
    assert pm["nulls_remaining"] == 0


def test_process_metrics_direct():
    raw = generate_payments(n=3_000)
    clean, log = clean_payments(raw)
    pm = process_metrics(raw, clean, log)
    assert pm["rows_in"] == len(raw) and pm["rows_out"] == len(clean)


def test_report_segments_and_comparison(report):
    names = {s["segment"] for s in report["channel_segments"]}
    assert names == {"wallet", "card", "bank_transfer", "pay_later"}
    for s in report["channel_segments"]:
        assert s["ci_low"] <= s["fraud_rate"] <= s["ci_high"]
    assert 0.0 <= report["segment_comparison"]["p_value"] <= 1.0
    assert report["weekly_trend"]


def test_summary_lines_are_plain_and_numbered(report):
    lines = stakeholder_summary(report)
    assert lines == report["summary_lines"]
    assert len(lines) >= 4
    assert "clean payments" in lines[0]
    assert any("Highest fraud rate" in line for line in lines)


def test_report_is_deterministic():
    a = stakeholder_ds_report(n=4_000)
    b = stakeholder_ds_report(n=4_000)
    assert a["process"] == b["process"]
    assert a["summary_lines"] == b["summary_lines"]
