import json

import pytest

from ssd_tool.cli import main

HEALTHY = "fixtures/healthy_client_drive.json"
FAILING = "fixtures/failing_enterprise_drive.json"


def test_identify_prints_model(capsys):
    assert main(["--device", HEALTHY, "identify"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["model"] == "SanDisk Ultra 3D NVMe 2TB"
    assert data["firmware"] == "211070WD"


def test_health_prints_temperature(capsys):
    assert main(["--device", HEALTHY, "health"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["temperature_celsius"] == 45
    assert data["media_errors"] == 0


def test_validate_json_exits_zero_for_healthy(capsys):
    assert main(["--device", HEALTHY, "validate"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "PASS"


def test_validate_csv_has_header_and_rows(capsys):
    assert main(["--device", HEALTHY, "validate", "--format", "csv"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("model,serial,check,severity")
    assert len(lines) == 8  # header + 7 checks


def test_validate_failing_drive_exits_one(capsys):
    assert main(["--device", FAILING, "validate"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "FAIL"


def test_validate_writes_output_file(tmp_path):
    out = tmp_path / "report.json"
    assert main(["--device", HEALTHY, "validate", "--output", str(out)]) == 0
    assert json.loads(out.read_text())["verdict"] == "PASS"


def test_release_gate_blocks_failing_drive(capsys):
    assert main(["--device", FAILING, "release-gate"]) == 1
    assert "release blocked" in capsys.readouterr().out


def test_release_gate_allows_healthy_drive(capsys):
    assert main(["--device", HEALTHY, "release-gate"]) == 0
    assert "all checks passed" in capsys.readouterr().out


def test_missing_device_file_exits_two(capsys):
    assert main(["--device", "fixtures/nope.json", "identify"]) == 2
    assert "error" in capsys.readouterr().err


def test_bad_arguments_exit():
    with pytest.raises(SystemExit):
        main(["--device", HEALTHY])
