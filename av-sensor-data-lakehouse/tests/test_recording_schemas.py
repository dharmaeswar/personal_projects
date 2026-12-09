"""Tests for recording generation and schema registry."""
from lakehouse.recording import SENSORS, generate_recording
from lakehouse.schemas import Field, Schema, SchemaRegistry, default_registry


def test_recording_has_all_six_sensors():
    rec = generate_recording("r1", "veh-01", "2026-12-04", 1_700_000_000, 10, seed=1)
    assert set(rec.streams) == set(SENSORS)
    assert rec.total_samples > 0


def test_sensor_rates_match_duration():
    rec = generate_recording("r1", "veh-01", "2026-12-04", 1_700_000_000, 10, seed=1, drop_rate=0.0)
    assert rec.stream("imu").count == 2000
    assert rec.stream("camera").count == 300
    assert rec.stream("gnss").count == 10


def test_recording_is_deterministic():
    a = generate_recording("r1", "veh-01", "2026-12-04", 1_700_000_000, 10, seed=7)
    b = generate_recording("r1", "veh-01", "2026-12-04", 1_700_000_000, 10, seed=7)
    assert a.total_samples == b.total_samples
    assert a.stream("imu").samples == b.stream("imu").samples


def test_dropped_samples_counted():
    rec = generate_recording("r1", "veh-01", "2026-12-04", 1_700_000_000, 10, seed=1, drop_rate=0.5)
    assert rec.stream("imu").dropped > 0
    assert rec.stream("imu").count + rec.stream("imu").dropped == 2000


def test_default_registry_covers_all_sensors():
    registry = default_registry()
    for sensor in SENSORS:
        assert registry.current(sensor).sensor == sensor


def test_valid_payload_passes():
    registry = default_registry()
    assert registry.current("imu").validate_record({"ax": 0.1, "ay": -0.2, "gz": 0.0}) == []


def test_missing_required_field_flagged():
    registry = default_registry()
    violations = registry.current("gnss").validate_record({"lat": 37.4, "lon": -122.0})
    assert any("fix" in v for v in violations)


def test_out_of_range_value_flagged():
    registry = default_registry()
    violations = registry.current("telemetry").validate_record({"speed_kph": 400, "steer_deg": 0})
    assert any("speed_kph" in v for v in violations)


def test_unknown_field_flagged():
    registry = default_registry()
    violations = registry.current("radar").validate_record(
        {"targets": 3, "range_m": 50.0, "bogus": 1})
    assert any("unknown field" in v for v in violations)


def test_optional_field_addition_is_minor_version():
    registry = default_registry()
    new = registry.evolve("camera", [Field("gain", "float", required=False)])
    assert new.version == 1 and new.minor == 1


def test_required_field_addition_is_major_version():
    registry = default_registry()
    new = registry.evolve("lidar", [Field("intensity", "int", required=True)])
    assert new.version == 2 and new.minor == 0


def test_removed_field_is_major_version():
    registry = default_registry()
    new = registry.evolve("imu", [], removed=["gz"])
    assert new.version == 2
    assert "gz" not in new.field_names()


def test_duplicate_registration_rejected():
    registry = SchemaRegistry()
    registry.register(Schema(sensor="imu", version=1, fields=[]))
    try:
        registry.register(Schema(sensor="imu", version=1, fields=[]))
    except ValueError:
        return
    raise AssertionError("duplicate schema registration was accepted")


def test_unknown_sensor_raises():
    registry = default_registry()
    try:
        registry.current("sonar")
    except KeyError:
        return
    raise AssertionError("unknown sensor did not raise")
