import os

from tool_test_automation import log_debug

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "..", "examples", "debug.log")

SAMPLE = """2026-12-09 10:00:20 [ERROR] chamber: heater timeout after 30s
2026-12-09 10:00:21 [ERROR] chamber: heater timeout after 45s
2026-12-09 10:00:22 [WARN] pump: pressure drift 0.4 Torr above setpoint
not a log line
"""


def test_parse_extracts_fields():
    parsed = log_debug.parse_log(SAMPLE)
    first = parsed["entries"][0]
    assert first["timestamp"] == "2026-12-09 10:00:20"
    assert first["level"] == "ERROR"
    assert first["module"] == "chamber"
    assert first["message"] == "heater timeout after 30s"
    assert parsed["unparsed"] == 1


def test_signature_normalises_numbers():
    assert log_debug.signature("heater timeout after 30s") == \
        "heater timeout after #s"
    assert log_debug.signature("heater timeout after 45s") == \
        "heater timeout after #s"


def test_triage_counts_by_level_and_module():
    summary = log_debug.triage(log_debug.parse_log(SAMPLE))
    assert summary["total"] == 3
    assert summary["by_level"] == {"ERROR": 2, "WARN": 1}
    assert summary["by_module"] == {"chamber": 2, "pump": 1}
    assert summary["unparsed"] == 1


def test_triage_ranks_repeated_error_first():
    summary = log_debug.triage(log_debug.parse_log(SAMPLE))
    assert summary["top_errors"] == [("heater timeout after #s", 2)]


def test_seeded_log_triage():
    with open(LOG, encoding="utf-8") as fh:
        summary = log_debug.triage(log_debug.parse_log(fh.read()))
    assert summary["total"] == 9
    assert summary["by_level"] == {"DEBUG": 1, "ERROR": 2,
                                    "INFO": 4, "WARN": 2}
    assert summary["top_errors"] == [("heater timeout after #s", 2)]
    assert summary["unparsed"] == 0
