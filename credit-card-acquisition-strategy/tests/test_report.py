"""Tests for the assembled strategy report."""
import json
import os
import tempfile

from card_strategy.portfolio import generate_applications
from card_strategy.report import build_report, render_text, write_report


def test_report_is_deterministic():
    apps = generate_applications(1000, seed=42)
    assert build_report(apps, seed=42) == build_report(apps, seed=42)


def test_report_sql_reconciliation_has_no_gaps():
    apps = generate_applications(2000, seed=42)
    report = build_report(apps, seed=42)
    assert report["sql_reconciliation_gaps"] == []


def test_report_text_names_recommendation():
    apps = generate_applications(1000, seed=42)
    text = render_text(build_report(apps, seed=42))
    assert "Recommendation: " in text
    assert "Segment performance" in text


def test_write_report_creates_both_files():
    apps = generate_applications(500, seed=42)
    report = build_report(apps, seed=42)
    with tempfile.TemporaryDirectory() as tmp:
        write_report(report, tmp)
        assert os.path.exists(os.path.join(tmp, "strategy_report.txt"))
        with open(os.path.join(tmp, "strategy_report.json")) as f:
            loaded = json.load(f)
        assert loaded["applications"] == 500
