"""Tests for the customer report: status, counts, quarantine visibility."""

from datetime import date

from mvr_records.pipeline import ScreeningPipeline
from mvr_records.providers import seeded_providers
from mvr_records.report import build_report, render_json, render_text

TODAY = date(2026, 12, 7)


def report_for(license_number, driver_name):
    pipeline = ScreeningPipeline(seeded_providers(), today=TODAY)
    result = pipeline.run_order("ORD-1", license_number, driver_name)
    return build_report(result)


def test_clean_driver_report_is_clear():
    report = report_for("NY1234567", "Alice Johnson")
    assert report["screening_status"] == "CLEAR"
    assert report["records_delivered"] == 1
    assert report["records_quarantined"] == 0


def test_flagged_driver_report_is_flagged():
    report = report_for("CA9876543", "Bob Martinez")
    assert report["screening_status"] == "FLAGGED"
    assert report["records_delivered"] == 1  # suspension only; DUI quarantined
    assert report["records_quarantined"] == 1


def test_report_text_names_quarantine_reason():
    report = report_for("TX5551212", "Carol Lee")
    text = render_text(report)
    assert "unknown violation code ZZZ-99" in text
    assert "violation date missing" in text


def test_report_json_round_trips():
    import json

    report = report_for("NY1234567", "Alice Johnson")
    parsed = json.loads(render_json(report))
    assert parsed["order_id"] == "ORD-1"
    assert parsed["violations"][0]["category"] == "SPEEDING"
