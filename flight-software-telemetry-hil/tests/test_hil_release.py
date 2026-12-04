from flight_telemetry.hil import SCENARIOS, run_all
from flight_telemetry.release import run_release


def test_all_scenarios_pass():
    results = run_all()
    assert len(results) == 5
    assert all(r.passed for r in results), [r.failures for r in results if not r.passed]


def test_scenario_names_cover_the_bench():
    names = {fn().name for fn in SCENARIOS}
    assert names == {
        "nominal_ascent",
        "sensor_dropout",
        "crc_corruption",
        "valve_stuck",
        "watchdog_timeout",
    }


def test_nominal_ascent_evidence():
    from flight_telemetry.hil import scenario_nominal_ascent

    result = scenario_nominal_ascent()
    assert result.passed is True
    assert result.evidence["received"] == 300
    assert result.evidence["final_mode"] == "ASCENT"


def test_dropout_evidence_counts():
    from flight_telemetry.hil import scenario_sensor_dropout

    result = scenario_sensor_dropout()
    assert result.passed is True
    assert result.evidence["sequence_gaps"] == 20
    assert result.evidence["crc_failures"] == 0


def test_release_gate_passes_on_clean_bench():
    report = run_release("0.1.0")
    assert report.passed is True
    assert report.summary()["verdict"] == "PASS"
    assert report.summary()["scenarios_passed"] == 5


def test_release_gate_blocks_on_failure(monkeypatch):
    import flight_telemetry.hil as hil

    real = hil.scenario_nominal_ascent

    def broken():
        result = real()
        result.passed = False
        result.failures.append("forced failure for gate test")
        return result

    monkeypatch.setattr(hil, "scenario_nominal_ascent", broken)
    monkeypatch.setattr(hil, "SCENARIOS", (broken,) + hil.SCENARIOS[1:])
    report = run_release("0.1.0-test")
    assert report.passed is False
    assert report.summary()["verdict"] == "FAIL"
    assert "nominal_ascent" in report.summary()["failed"]
