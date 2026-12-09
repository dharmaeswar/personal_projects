import csv
import io
import json

from tool_test_automation import regression, report

SUITE = regression.run_suite({
    "scenarios": [
        {"name": "good",
         "steps": [{"name": "heat", "action": "heat_to",
                    "target": 100, "expect": {"temp": [95, 105]}}]},
        {"name": "bad",
         "steps": [{"name": "heat low", "action": "heat_to",
                    "target": 100, "expect": {"temp": [195, 205]}}]},
    ],
})


def test_json_report_round_trips():
    text = report.write_json_report(SUITE)
    loaded = json.loads(text)
    assert loaded["total"] == 2
    assert loaded["passed"] == 1
    assert loaded["failed"] == 1


def test_csv_report_has_header_and_both_rows():
    text = report.write_csv_report(SUITE)
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["scenario", "step", "action", "passed",
                       "failures"]
    assert rows[1] == ["good", "heat", "heat_to", "PASS", ""]
    assert rows[2][0] == "bad" and rows[2][3] == "FAIL"
    assert "temp 100.0 outside [195, 205]" in rows[2][4]
