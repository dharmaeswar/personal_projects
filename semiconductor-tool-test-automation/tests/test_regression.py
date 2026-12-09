import json
import os

from tool_test_automation import regression

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "..", "examples", "recipe_spec.json")


def test_chamber_starts_at_ambient():
    chamber = regression.Chamber()
    assert chamber.state()["temp"] == 25.0
    assert chamber.state()["interlock"] is False


def test_heat_to_reaches_target_without_interlock():
    chamber = regression.Chamber()
    chamber.heat_to(200)
    assert chamber.state()["temp"] == 200.0
    assert chamber.state()["interlock"] is False


def test_heat_past_safe_limit_trips_interlock():
    chamber = regression.Chamber()
    chamber.heat_to(320)
    assert chamber.state()["interlock"] is True


def test_pump_to_reaches_target():
    chamber = regression.Chamber()
    chamber.pump_to(5)
    assert chamber.state()["pressure"] == 5.0


def test_open_valve_under_vacuum_trips_interlock():
    chamber = regression.Chamber()
    chamber.pump_to(0.2)
    chamber.open_valve()
    assert chamber.state()["interlock"] is True


def test_wait_drifts_slowly_toward_ambient():
    chamber = regression.Chamber()
    chamber.heat_to(200)
    chamber.wait(10)
    assert 195.0 <= chamber.state()["temp"] <= 200.0


def test_scenario_failure_reports_the_missed_expectation():
    result = regression.run_scenario({
        "name": "bad_temp",
        "steps": [{"name": "heat low", "action": "heat_to",
                   "target": 100,
                   "expect": {"temp": [195, 205]}}],
    })
    assert result["passed"] is False
    assert "temp 100.0 outside [195, 205]" in \
        result["steps"][0]["failures"]


def test_unknown_action_raises():
    try:
        regression.run_scenario({
            "name": "bad",
            "steps": [{"action": "explode"}],
        })
    except ValueError as exc:
        assert "unknown action: explode" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_seeded_spec_passes_end_to_end():
    with open(SPEC, encoding="utf-8") as fh:
        suite = regression.run_suite(json.load(fh))
    assert suite["total"] == 3
    assert suite["passed"] == 3
    assert suite["failed"] == 0
    assert suite["steps_total"] == 9
    assert suite["steps_passed"] == 9
