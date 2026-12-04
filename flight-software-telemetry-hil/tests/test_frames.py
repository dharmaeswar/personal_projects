import pytest

from flight_telemetry.frames import CHANNELS, TelemetryFrame, crc16_ccitt


def _frame(seq=1, mode="PRELAUNCH", **channels):
    base = {name: 0.0 for name in CHANNELS}
    base.update({"accel_z_g": 1.0, "tank_pressure_psi": 3200.0, "temp_c": 21.0})
    base.update(channels)
    return TelemetryFrame(seq=seq, tick_ms=seq * 100, mode=mode, channels=base)


def test_crc_known_vector():
    # CRC-16/CCITT-FALSE of "123456789" is 0x29B1.
    assert crc16_ccitt(b"123456789") == 0x29B1


def test_crc_changes_with_payload():
    assert crc16_ccitt(b"a") != crc16_ccitt(b"b")


def test_encode_decode_roundtrip():
    frame = _frame(seq=7, mode="ASCENT", accel_z_g=2.6)
    decoded = TelemetryFrame.decode(frame.encode())
    assert decoded.seq == 7
    assert decoded.mode == "ASCENT"
    assert decoded.tick_ms == 700
    assert decoded.channel("accel_z_g") == pytest.approx(2.6)
    assert decoded.crc == frame.crc


def test_decode_rejects_corrupted_payload():
    raw = bytearray(_frame(seq=3).encode())
    raw[10] ^= 0xFF
    with pytest.raises(ValueError):
        TelemetryFrame.decode(bytes(raw))


def test_decode_rejects_short_frame():
    with pytest.raises(ValueError):
        TelemetryFrame.decode(b"\x00")


def test_decode_rejects_unknown_mode():
    frame = TelemetryFrame(seq=1, tick_ms=100, mode="ORBIT", channels={})
    with pytest.raises(ValueError):
        TelemetryFrame.decode(frame.encode())


def test_channel_lookup_rejects_unknown_name():
    with pytest.raises(KeyError):
        _frame().channel("thrust_kn")


def test_seal_is_deterministic():
    assert _frame(seq=5).seal().crc == _frame(seq=5).seal().crc
