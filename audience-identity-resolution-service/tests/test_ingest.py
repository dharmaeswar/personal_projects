import pytest

from identity_service.ingest import ingest, validate_event

GOOD = {
    "ts": "2026-11-20T14:03:11Z",
    "identifiers": {"device_id": "tv-1"},
    "channel": "ctv",
    "event_type": "impression",
}


def test_valid_event_is_accepted():
    report = ingest([GOOD])
    assert report.total == 1
    assert len(report.accepted) == 1
    assert report.quarantined == []


def test_unknown_channel_is_quarantined_with_reason():
    report = ingest([{**GOOD, "channel": "billboard"}])
    assert len(report.quarantined) == 1
    assert "channel" in report.quarantined[0].reason


def test_unparseable_timestamp_is_quarantined():
    report = ingest([{**GOOD, "ts": "yesterday-ish"}])
    assert len(report.quarantined) == 1
    assert "ts" in report.quarantined[0].reason


def test_missing_identifiers_is_quarantined():
    bad = {k: v for k, v in GOOD.items() if k != "identifiers"}
    report = ingest([bad])
    assert len(report.quarantined) == 1
    assert "identifiers" in report.quarantined[0].reason


def test_unknown_identifier_type_is_quarantined():
    report = ingest([{**GOOD, "identifiers": {"ssn": "123"}}])
    assert len(report.quarantined) == 1
    assert "identifier type" in report.quarantined[0].reason


def test_unknown_event_type_is_quarantined():
    report = ingest([{**GOOD, "event_type": "hover"}])
    assert len(report.quarantined) == 1
    assert "event_type" in report.quarantined[0].reason


def test_quarantine_threshold_breach_is_flagged():
    events = [GOOD, {**GOOD, "channel": "billboard"}, {**GOOD, "ts": "nope"}]
    report = ingest(events, quarantine_threshold=0.05)
    assert report.quarantine_rate == pytest.approx(2 / 3)
    assert report.threshold_breached is True


def test_quarantine_below_threshold_is_not_flagged():
    events = [GOOD] * 20 + [{**GOOD, "channel": "billboard"}]
    report = ingest(events, quarantine_threshold=0.05)
    assert report.threshold_breached is False


def test_validate_event_normalises_and_parses_ts():
    normalised, ts = validate_event(GOOD)
    assert normalised["channel"] == "ctv"
    assert ts.year == 2026 and ts.tzinfo is not None
