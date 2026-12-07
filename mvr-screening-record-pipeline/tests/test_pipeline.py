"""End-to-end pipeline tests: events, dedupe, quarantine, retry, incidents."""

from datetime import date

from mvr_records.pipeline import (
    ORDER_PLACED,
    RECORDS_RETRIEVED,
    REPORT_READY,
    ScreeningPipeline,
)
from mvr_records.providers import Provider, ProviderRecord, seeded_providers

TODAY = date(2026, 12, 7)


def run(license_number, driver_name, providers=None, order_id="ORD-1"):
    pipeline = ScreeningPipeline(providers or seeded_providers(), today=TODAY)
    return pipeline.run_order(order_id, license_number, driver_name)


def test_clean_driver_one_record_delivered_no_quarantine():
    result = run("NY1234567", "Alice Johnson")
    assert len(result.records) == 1
    assert result.records[0]["violation_category"] == "SPEEDING"
    assert result.quarantined == []
    assert result.incidents == []


def test_same_violation_from_two_providers_deduped_to_one():
    result = run("NY1234567", "Alice Johnson")
    # 2 raw sightings (one per provider) collapse to 1 delivered record.
    assert len(result.records) == 1


def test_events_run_in_lifecycle_order():
    result = run("NY1234567", "Alice Johnson")
    assert result.events[0] == ORDER_PLACED
    assert result.events[-1] == REPORT_READY
    assert RECORDS_RETRIEVED in result.events


def test_transient_provider_failure_is_retried_and_succeeds():
    # Provider B fails its first call; the pipeline retries and still gets
    # the record, with no incident logged.
    result = run("NY1234567", "Alice Johnson")
    assert len(result.records) == 1
    assert result.incidents == []


def test_messy_driver_suspension_delivered_duplicate_sighting_deduped():
    result = run("CA9876543", "Bob Martinez")
    # Two SUS-30 sightings from provider A dedupe to one delivered record;
    # the DUI from provider B is quarantined (9 days late, past the stale
    # window), so it is not delivered.
    categories = sorted(r["violation_category"] for r in result.records)
    assert categories == ["SUSPENSION"]
    assert len(result.quarantined) == 1


def test_stale_dui_record_is_quarantined_not_delivered():
    result = run("CA9876543", "Bob Martinez")
    # The DUI arrived 9 days late, past the 7-day stale window.
    assert all(r["violation_category"] != "DUI" for r in result.records)
    assert any("9 days late" in q["reason"] for q in result.quarantined)


def test_unknown_code_and_missing_date_quarantined():
    result = run("TX5551212", "Carol Lee")
    assert result.records == []
    reasons = " ".join(q["reason"] for q in result.quarantined)
    assert "unknown violation code ZZZ-99" in reasons
    assert "violation date missing" in reasons


def test_unordered_license_never_leaks_into_a_report():
    result = run("NY1234567", "Alice Johnson")
    assert all(r["license_number"] != "FL0000001" for r in result.records)


def test_provider_that_stays_down_logs_incident_and_order_completes():
    providers = seeded_providers()
    providers["state-dmv-b"] = Provider(name="state-dmv-b", unavailable=True)
    result = run("NY1234567", "Alice Johnson", providers=providers)
    assert len(result.records) == 1  # provider A still delivered
    assert len(result.incidents) == 1
    assert "unavailable" in result.incidents[0]["summary"]


def test_provider_failing_every_attempt_logs_incident_with_root_cause():
    providers = {
        "flaky": Provider(name="flaky", fail_times=99),
    }
    result = run("NY1234567", "Alice Johnson", providers=providers)
    assert result.records == []
    assert len(result.incidents) == 1
    assert "3 attempts" in result.incidents[0]["summary"]
    assert "root_cause" in result.incidents[0]
