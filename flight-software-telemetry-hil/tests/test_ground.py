from flight_telemetry.frames import CHANNELS, TelemetryFrame
from flight_telemetry.ground import GroundStation


def _frame(seq, mode="PRELAUNCH", **channels):
    base = {name: 0.0 for name in CHANNELS}
    base.update({"accel_z_g": 1.0, "tank_pressure_psi": 3200.0, "temp_c": 21.0})
    base.update(channels)
    return TelemetryFrame(seq=seq, tick_ms=seq * 100, mode=mode, channels=base).encode()


def test_clean_run_is_clean():
    ground = GroundStation()
    for seq in range(1, 11):
        ground.ingest(_frame(seq))
    assert ground.report.clean is True
    assert ground.report.accepted == 10


def test_crc_failure_counted_and_alerted():
    ground = GroundStation()
    raw = bytearray(_frame(1))
    raw[10] ^= 0xFF
    assert ground.ingest(bytes(raw)) is None
    assert ground.report.crc_failures == 1
    assert ground.report.alerts[0].kind == "crc"


def test_sequence_gap_detected():
    ground = GroundStation()
    ground.ingest(_frame(1))
    ground.ingest(_frame(3))
    assert ground.report.sequence_gaps == 1
    assert ground.report.alerts[-1].kind == "gap"


def test_duplicate_rejected():
    ground = GroundStation()
    ground.ingest(_frame(1))
    assert ground.ingest(_frame(1)) is None
    assert ground.report.duplicates == 1


def test_limit_violation_alerted():
    ground = GroundStation()
    ground.ingest(_frame(1, temp_c=200.0))
    assert ground.report.limit_violations == 1
    assert ground.report.alerts[-1].kind == "limit"
    assert ground.report.clean is False


def test_out_of_order_frame_counts_as_gap():
    ground = GroundStation()
    ground.ingest(_frame(2))
    ground.ingest(_frame(1))
    assert ground.report.sequence_gaps == 1


def test_summary_matches_counts():
    ground = GroundStation()
    ground.ingest(_frame(1))
    ground.ingest(_frame(2, temp_c=200.0))
    summary = ground.report.summary()
    assert summary["received"] == 2
    assert summary["accepted"] == 2
    assert summary["limit_violations"] == 1
    assert summary["clean"] is False
