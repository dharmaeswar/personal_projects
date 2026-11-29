import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.events import parse_event  # noqa: E402
from shipment_stream.warehouse import PartitionedTable  # noqa: E402

BASE = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)


def _ev(event_id, shipment="SHIP-1001", scan="arrive", ts=None):
    return parse_event(
        {
            "event_id": event_id,
            "shipment_id": shipment,
            "hub_code": "MEM",
            "scan_type": scan,
            "event_ts": (ts or BASE).isoformat(),
            "weight_kg": 2.5,
        }
    )


def test_insert_partitions_by_event_date():
    table = PartitionedTable()
    table.insert([_ev("e1"), _ev("e2", ts=datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc))])
    assert len(table.partition("2026-11-25")) == 1
    assert len(table.partition("2026-11-26")) == 1
    assert table.total_rows() == 2


def test_latest_status_picks_newest_scan():
    table = PartitionedTable()
    table.insert(
        [
            _ev("e1", scan="pickup", ts=BASE),
            _ev("e2", scan="delivered", ts=datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc)),
        ]
    )
    status = table.latest_status()
    assert status["SHIP-1001"]["scan_type"] == "delivered"


def test_latest_status_tie_breaks_on_event_id():
    table = PartitionedTable()
    table.insert([_ev("e2", scan="depart"), _ev("e1", scan="arrive")])
    status = table.latest_status()
    assert status["SHIP-1001"]["event_id"] == "e2"


def test_backfill_replaces_partition():
    table = PartitionedTable()
    table.insert([_ev("e1"), _ev("e2")])
    assert table.backfill("2026-11-25", [_ev("e3", scan="delivered")]) == 1
    assert table.total_rows() == 1
    assert table.partition("2026-11-25")[0]["event_id"] == "e3"


def test_schema_evolution_adds_column_with_none_default():
    table = PartitionedTable()
    table.insert([_ev("e1")])
    ev2 = _ev("e2")
    ev2 = parse_event({**ev2.to_dict(), "customs_hold": True})
    table.insert([ev2])
    assert "customs_hold" in table.columns
    assert table.partition("2026-11-25")[0]["customs_hold"] is None
    assert table.partition("2026-11-25")[1]["customs_hold"] is True


def test_scans_per_shipment_counts():
    table = PartitionedTable()
    table.insert([_ev("e1"), _ev("e2", shipment="SHIP-1002"), _ev("e3")])
    assert table.scans_per_shipment() == {"SHIP-1001": 2, "SHIP-1002": 1}
