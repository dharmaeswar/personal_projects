"""Tests for usage metering and daily billing."""

import pytest

from subscription_billing.metering import (
    DailyBill, MeteringCollector, RateCard, UsageEvent,
)

RATES = RateCard({("atlas-compute", "compute-hours"): 120,
                  ("atlas-storage", "storage-gb-days"): 5})
DAY1 = 1_800_000_000  # 2027-01-15 UTC
DAY2 = DAY1 + 86_400


def _event(event_id, customer="cust-1", service="atlas-compute",
           meter="compute-hours", quantity=10.0, timestamp=DAY1,
           dedup_id=""):
    return UsageEvent(event_id=event_id, customer_id=customer,
                      service=service, meter=meter, quantity=quantity,
                      timestamp=timestamp, dedup_id=dedup_id)


def test_ingest_is_idempotent_on_replay():
    collector = MeteringCollector()
    event = _event("evt-u1")
    first = collector.ingest(event)
    assert first["status"] == "accepted"
    again = collector.ingest(event)
    assert again == first
    assert collector.aggregate("cust-1", "2027-01-15") == {
        ("atlas-compute", "compute-hours"): 10.0}


def test_negative_quantity_rejected_and_never_stored():
    collector = MeteringCollector()
    result = collector.ingest(_event("evt-u2", quantity=-3.0))
    assert result["status"] == "failed"
    assert collector.aggregate("cust-1", "2027-01-15") == {}


def test_aggregation_splits_by_day_and_meter():
    collector = MeteringCollector()
    collector.ingest(_event("evt-u3", quantity=10.0, timestamp=DAY1))
    collector.ingest(_event("evt-u4", quantity=5.0, timestamp=DAY1))
    collector.ingest(_event("evt-u5", quantity=7.0, timestamp=DAY2))
    collector.ingest(_event("evt-u6", service="atlas-storage",
                            meter="storage-gb-days", quantity=100.0,
                            timestamp=DAY1))
    day1 = collector.aggregate("cust-1", "2027-01-15")
    assert day1[("atlas-compute", "compute-hours")] == 15.0
    assert day1[("atlas-storage", "storage-gb-days")] == 100.0
    assert collector.aggregate("cust-1", "2027-01-16") == {
        ("atlas-compute", "compute-hours"): 7.0}


def test_daily_bill_prices_usage_and_is_stable_on_regeneration():
    collector = MeteringCollector()
    collector.ingest(_event("evt-u7", quantity=10.0))
    collector.ingest(_event("evt-u8", service="atlas-storage",
                            meter="storage-gb-days", quantity=100.0))
    bill = collector.generate_daily_bill("cust-1", "2027-01-15", RATES)
    assert isinstance(bill, DailyBill)
    assert bill.total_minor == 10 * 120 + 100 * 5
    assert bill.version == 1
    assert len(bill.line_items) == 2
    again = collector.generate_daily_bill("cust-1", "2027-01-15", RATES)
    assert again.version == 1
    assert again.total_minor == bill.total_minor


def test_late_event_bumps_bill_version_on_regeneration():
    collector = MeteringCollector()
    collector.ingest(_event("evt-u9", quantity=10.0))
    first = collector.generate_daily_bill("cust-1", "2027-01-15", RATES)
    assert first.total_minor == 1200
    # late-arriving usage for the same day, ingested after billing
    collector.ingest(_event("evt-u10", quantity=5.0))
    corrected = collector.generate_daily_bill("cust-1", "2027-01-15", RATES)
    assert corrected.version == 2
    assert corrected.total_minor == 1800


def test_out_of_order_ingest_gives_same_totals():
    first = MeteringCollector()
    first.ingest(_event("evt-u11", quantity=4.0, timestamp=DAY2))
    first.ingest(_event("evt-u12", quantity=6.0, timestamp=DAY1))
    second = MeteringCollector()
    second.ingest(_event("evt-u12", quantity=6.0, timestamp=DAY1))
    second.ingest(_event("evt-u11", quantity=4.0, timestamp=DAY2))
    assert first.aggregate("cust-1", "2027-01-15") == \
        second.aggregate("cust-1", "2027-01-15")
    assert first.aggregate("cust-1", "2027-01-16") == \
        second.aggregate("cust-1", "2027-01-16")


def test_unpriced_meter_is_an_error_not_a_silent_drop():
    collector = MeteringCollector()
    collector.ingest(_event("evt-u13", meter="mystery-meter"))
    with pytest.raises(ValueError, match="no rate for meter"):
        collector.generate_daily_bill("cust-1", "2027-01-15", RATES)


def test_empty_day_bills_zero():
    collector = MeteringCollector()
    bill = collector.generate_daily_bill("cust-1", "2027-01-15", RATES)
    assert bill.total_minor == 0
    assert bill.line_items == []
