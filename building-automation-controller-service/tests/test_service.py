"""End-to-end tests for the BAS service layer."""

import os

from bas_controller.service import BASService
from bas_controller.telemetry import Reading

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _service():
    return BASService(os.path.join(BASE, "data", "zones.json"))


def test_ingest_runs_control_cycle_and_returns_command():
    service = _service()
    result = service.ingest_reading(Reading(
        zone_id="Z-101", ts="2026-11-30T08:00:00", temp_c=24.0,
        humidity_pct=45.0, co2_ppm=800, damper_pct=40.0))
    assert result["stored"] is True
    assert result["command"]["cooling"] is True
    assert result["command"]["damper_pct"] == 40.0


def test_ingest_rejects_bad_reading_without_control_cycle():
    service = _service()
    result = service.ingest_reading(Reading(
        zone_id="Z-101", ts="2026-11-30T08:00:00", temp_c=99.0,
        humidity_pct=45.0, co2_ppm=800, damper_pct=10.0))
    assert result["stored"] is False
    assert result["problems"]


def test_high_co2_reading_raises_warning_alarm():
    service = _service()
    result = service.ingest_reading(Reading(
        zone_id="Z-102", ts="2026-11-30T08:00:00", temp_c=24.8,
        humidity_pct=48.0, co2_ppm=1350, damper_pct=46.0))
    kinds = [a["kind"] for a in result["alarms"]]
    assert "high_co2" in kinds


def test_zone_status_reports_latest_reading():
    service = _service()
    service.ingest_reading(Reading(
        zone_id="Z-103", ts="2026-11-30T08:00:00", temp_c=21.5,
        humidity_pct=44.0, co2_ppm=700, damper_pct=0.0))
    status = service.zone_status("Z-103")
    assert status["name"] == "Conference Room A"
    assert status["latest_temp_c"] == 21.5
    assert status["cooling"] is False


def test_zone_status_unknown_zone_returns_none():
    assert _service().zone_status("Z-999") is None


def test_daily_report_counts_zones_and_alarms():
    service = _service()
    service.ingest_reading(Reading(
        zone_id="Z-102", ts="2026-11-30T08:00:00", temp_c=24.8,
        humidity_pct=48.0, co2_ppm=1350, damper_pct=46.0))
    report = service.daily_report()
    assert report["zones_configured"] == 5
    assert report["zones_reporting"] == 1
    assert report["readings_stored"] == 1
    assert report["warning_alarms"] == 1
