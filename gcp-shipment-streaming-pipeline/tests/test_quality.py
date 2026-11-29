import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.cdc import ShipmentMaster  # noqa: E402
from shipment_stream.quality import (  # noqa: E402
    check_no_duplicate_event_ids,
    check_shipment_exists,
    compute_slis,
    run_all_checks,
)

NOW = datetime(2026, 11, 25, 23, 59, tzinfo=timezone.utc)


def _row(event_id="e1", shipment="SHIP-1001", hub="MEM", scan="arrive", weight=2.5):
    return {
        "event_id": event_id,
        "shipment_id": shipment,
        "hub_code": hub,
        "scan_type": scan,
        "event_ts": "2026-11-25T10:00:00+00:00",
        "weight_kg": weight,
        "source_system": "hub-scanner",
    }


def _master():
    m = ShipmentMaster()
    m.backfill([{"shipment_id": "SHIP-1001", "service_level": "ground"}])
    return m


def test_all_checks_pass_on_clean_rows():
    results = run_all_checks([_row()], _master())
    assert all(r.passed for r in results), [r.name for r in results if not r.passed]
    assert len(results) == 6


def test_missing_shipment_fails_referential_check():
    results = run_all_checks([_row(shipment="SHIP-9999")], _master())
    failed = [r for r in results if not r.passed]
    assert len(failed) == 1 and failed[0].name == "shipment_exists_in_master"


def test_duplicate_event_ids_detected():
    result = check_no_duplicate_event_ids([_row("e1"), _row("e1")])
    assert result.passed is False and len(result.failed_rows) == 1


def test_shipment_exists_check_passes():
    assert check_shipment_exists([_row()], _master()).passed is True


def test_sli_freshness_and_completeness():
    rows = [_row(), _row("e2")]
    slis = compute_slis(rows, NOW, {"MEM": 4})
    assert slis.received == 2 and slis.expected == 4
    assert slis.completeness == 0.5
    # Newest event 10:00, now 23:59 -> ~839 minutes old.
    assert 830 < slis.freshness_minutes < 850


def test_sli_empty_rows():
    slis = compute_slis([], NOW, {"MEM": 4})
    assert slis.freshness_minutes is None
    assert slis.completeness == 0.0
