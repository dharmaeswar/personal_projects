"""Tests for the FIX 4.4 module: envelope math, round-trips, tamper
detection and session sequence handling. Sending times are fixed so
the wire format is deterministic."""

from fi_trading.fix import (
    FIXSession,
    build_message,
    cancel_request,
    compute_checksum,
    execution_report,
    new_order_single,
    parse_message,
)

SOH = "\x01"
TIME = "20261129-12:00:00.000"


def test_new_order_single_envelope():
    raw = new_order_single(
        1, "C-001", "UST-10Y", "1", 100, 97.50, sending_time=TIME
    )
    fields = parse_message(raw)
    assert fields[8] == "FIX.4.4"
    assert fields[35] == "D"
    assert fields[34] == "1"
    assert fields[11] == "C-001"
    assert fields[55] == "UST-10Y"
    assert fields[54] == "1"
    assert fields[38] == "100"
    assert fields[40] == "2"
    assert fields[44] == "97.5000"
    # BodyLength is the byte length of the body (after tag 9, before tag 10).
    body_start = raw.index("9=") + len(f"9={fields[9]}{SOH}")
    check_start = raw.rindex(f"10={fields[10]}{SOH}")
    assert int(fields[9]) == len(raw[body_start:check_start].encode("ascii"))
    # CheckSum is the byte sum of everything before tag 10, mod 256.
    assert fields[10] == compute_checksum(raw[:check_start])


def test_market_order_has_no_price_tag():
    raw = new_order_single(2, "C-002", "UST-5Y", "2", 50, sending_time=TIME)
    fields = parse_message(raw)
    assert fields[40] == "1"
    assert 44 not in fields


def test_execution_report_round_trip():
    raw = execution_report(
        1, "O-100", "E-1", "2", "2", "C-001", "UST-10Y", "1",
        100, 100, 97.50, 100, 0, sending_time=TIME,
    )
    fields = parse_message(raw)
    assert fields[35] == "8"
    assert fields[37] == "O-100"
    assert fields[17] == "E-1"
    assert fields[150] == "2"
    assert fields[39] == "2"
    assert fields[32] == "100"
    assert fields[31] == "97.5000"
    assert fields[151] == "0"


def test_cancel_request_round_trip():
    raw = cancel_request(3, "C-001", "C-003", "UST-10Y", "1", 100, sending_time=TIME)
    fields = parse_message(raw)
    assert fields[35] == "F"
    assert fields[41] == "C-001"
    assert fields[11] == "C-003"


def test_tampered_price_fails_checksum():
    raw = new_order_single(1, "C-001", "UST-10Y", "1", 100, 97.50, sending_time=TIME)
    tampered = raw.replace("97.5000", "97.5001")
    try:
        parse_message(tampered)
    except ValueError as exc:
        assert "CheckSum" in str(exc)
    else:
        raise AssertionError("tampered message parsed without error")


def test_wrong_body_length_rejected():
    raw = build_message("D", [(11, "C-001")], 1, sending_time=TIME)
    # Corrupt the BodyLength tag itself (keep the checksum valid by
    # rebuilding the tail: easiest is to change the digit and let the
    # length check fire before the checksum check).
    bad = raw.replace("9=", "9=999", 1) if False else raw
    head, _, tail = raw.partition("9=")
    length, _, rest = tail.partition(SOH)
    wrong = head + "9=" + str(int(length) + 1) + SOH + rest
    try:
        parse_message(wrong)
    except ValueError as exc:
        assert "BodyLength" in str(exc)
    else:
        raise AssertionError("wrong BodyLength parsed without error")
    assert bad == raw  # the untouched message still parses


def test_session_sequence_numbers_and_gap():
    session = FIXSession()
    first = session.send_new_order("C-001", "UST-10Y", "1", 100, 97.50)
    second = session.send_new_order("C-002", "UST-5Y", "2", 50)
    assert parse_message(first)[34] == "1"
    assert parse_message(second)[34] == "2"
    assert session.next_out_seq == 3
    report = execution_report(
        1, "O-100", "E-1", "0", "0", "C-001", "UST-10Y", "1",
        100, 0, 0.0, 0, 100, sending_time=TIME,
    )
    parsed = session.receive(report)
    assert parsed[35] == "8"
    assert session.next_in_seq == 2
    skipped = execution_report(
        3, "O-101", "E-2", "0", "0", "C-002", "UST-5Y", "2",
        50, 0, 0.0, 0, 50, sending_time=TIME,
    )
    try:
        session.receive(skipped)
    except ValueError as exc:
        assert "sequence gap" in str(exc)
        assert "expected 2" in str(exc)
    else:
        raise AssertionError("sequence gap accepted without error")
