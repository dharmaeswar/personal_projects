"""AV2O-style simulation suite: deploy scenarios as batch jobs, report pass/fail."""
import pytest

from batch_engine.engine import Engine
from batch_engine.scheduler import Node
from batch_engine.sdk import BatchSDK
from batch_engine.simtest import Scenario, SimulationSuite


def _sdk():
    nodes = [Node("n1", cpu_total=8, mem_total_gb=32, gpu_total=2)]
    return BatchSDK(Engine(nodes, throttle_burst=10))


def test_suite_passes_when_all_scenarios_succeed():
    sdk = _sdk()
    suite = SimulationSuite("nightly", "simulation", [
        Scenario("merge", "veh-1", "planner", duration_ticks=1),
        Scenario("dock", "veh-2", "controls", duration_ticks=2),
    ])
    suite.deploy(sdk)
    results = suite.run(sdk)
    assert all(r.passed for r in results)
    assert suite.summary(results) == {
        "suite": "nightly", "scenarios": 2, "passed": 2, "failed": 0,
    }


def test_suite_reports_failure_when_job_cannot_run():
    sdk = _sdk()
    suite = SimulationSuite("nightly", "simulation", [
        Scenario("too-big", "veh-1", "planner", cpu=99, mem_gb=99,
                 duration_ticks=1, max_ticks=3),
    ])
    suite.deploy(sdk)
    results = suite.run(sdk)
    assert results[0].passed is False
    assert results[0].state == "admitted"  # never placed on a node
    assert suite.summary(results)["failed"] == 1


def test_run_before_deploy_raises():
    sdk = _sdk()
    suite = SimulationSuite("nightly", "simulation", [
        Scenario("merge", "veh-1", "planner"),
    ])
    with pytest.raises(ValueError):
        suite.run(sdk)
