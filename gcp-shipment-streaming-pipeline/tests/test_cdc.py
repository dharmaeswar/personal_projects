import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.cdc import ShipmentMaster  # noqa: E402


def test_insert_then_update_then_delete():
    master = ShipmentMaster()
    assert master.apply_cdc(
        {"op": "insert", "shipment_id": "SHIP-1", "after": {"service_level": "ground"}}
    ) == "applied"
    assert master.records["SHIP-1"]["service_level"] == "ground"
    master.apply_cdc(
        {"op": "update", "shipment_id": "SHIP-1", "after": {"service_level": "overnight"}}
    )
    assert master.records["SHIP-1"]["service_level"] == "overnight"
    master.apply_cdc({"op": "delete", "shipment_id": "SHIP-1"})
    assert master.exists("SHIP-1") is False


def test_unknown_op_raises():
    master = ShipmentMaster()
    try:
        master.apply_cdc({"op": "merge", "shipment_id": "SHIP-1"})
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_missing_shipment_id_raises():
    master = ShipmentMaster()
    try:
        master.apply_cdc({"op": "insert", "after": {}})
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_schema_evolution_extras_carried():
    master = ShipmentMaster()
    master.apply_cdc(
        {
            "op": "insert",
            "shipment_id": "SHIP-2",
            "after": {"service_level": "ground", "new_field_from_producer": "x"},
        }
    )
    rec = master.records["SHIP-2"]
    assert rec["service_level"] == "ground"
    assert rec["extras"]["new_field_from_producer"] == "x"


def test_backfill_loads_snapshot():
    master = ShipmentMaster()
    n = master.backfill(
        [{"shipment_id": f"SHIP-{i}", "service_level": "ground"} for i in range(5)]
    )
    assert n == 5
    assert master.exists("SHIP-3") is True
