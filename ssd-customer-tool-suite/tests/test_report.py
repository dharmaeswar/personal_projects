import csv
import io
import json

from ssd_tool.device import load_device
from ssd_tool.report import release_gate, validate_device


def test_healthy_report_passes():
    report = validate_device(load_device("fixtures/healthy_client_drive.json"))
    assert report.verdict == "PASS"
    assert report.counts == {"PASS": 7, "WARN": 0, "FAIL": 0}


def test_failing_report_fails():
    report = validate_device(load_device("fixtures/failing_enterprise_drive.json"))
    assert report.verdict == "FAIL"
    assert report.counts["FAIL"] >= 4


def test_json_and_csv_agree():
    report = validate_device(load_device("fixtures/healthy_client_drive.json"))
    data = json.loads(report.to_json())
    rows = list(csv.DictReader(io.StringIO(report.to_csv())))
    assert data["verdict"] == "PASS"
    assert len(rows) == len(data["checks"]) == 7
    assert [r["check"] for r in rows] == [c["check"] for c in data["checks"]]
    assert all(r["severity"] == c["severity"]
               for r, c in zip(rows, data["checks"]))


def test_release_gate_blocks_on_fail():
    report = validate_device(load_device("fixtures/failing_enterprise_drive.json"))
    may_ship, reason = release_gate(report)
    assert may_ship is False
    assert "release blocked" in reason
    assert "media-errors" in reason


def test_release_gate_allows_healthy_drive():
    report = validate_device(load_device("fixtures/healthy_client_drive.json"))
    may_ship, reason = release_gate(report)
    assert may_ship is True
    assert "all checks passed" in reason
