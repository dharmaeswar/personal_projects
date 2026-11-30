"""AV-to-Offboard (AV2O) style simulation test harness.

Engineers define integration-test scenarios between virtual vehicles and
backend services; the harness deploys each scenario as a batch job through
the SDK, waits for it, and reports pass/fail per scenario. A scenario passes
only when its job succeeds within the tick budget.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .sdk import BatchSDK
from .tasks import TaskState


@dataclass
class Scenario:
    name: str
    vehicle_id: str
    service: str
    duration_ticks: int = 2
    cpu: float = 1.0
    mem_gb: float = 2.0
    gpu: int = 0
    priority: int = 5
    max_ticks: int = 50
    task_id: str | None = None


@dataclass
class ScenarioResult:
    scenario: str
    vehicle_id: str
    service: str
    state: str
    ticks_used: int
    passed: bool


class SimulationSuite:
    def __init__(self, name: str, tenant: str, scenarios: list[Scenario]) -> None:
        self.name = name
        self.tenant = tenant
        self.scenarios = scenarios

    def deploy(self, sdk: BatchSDK) -> None:
        for scenario in self.scenarios:
            scenario.task_id = sdk.submit_job(
                name=f"{self.name}/{scenario.name}",
                tenant=self.tenant,
                cpu=scenario.cpu,
                mem_gb=scenario.mem_gb,
                gpu=scenario.gpu,
                priority=scenario.priority,
                duration_ticks=scenario.duration_ticks,
            )

    def run(self, sdk: BatchSDK) -> list[ScenarioResult]:
        results = []
        for scenario in self.scenarios:
            if scenario.task_id is None:
                raise ValueError(f"scenario {scenario.name} was not deployed")
            start = sdk.engine.now
            task = sdk.wait(scenario.task_id, max_ticks=scenario.max_ticks)
            results.append(
                ScenarioResult(
                    scenario=scenario.name,
                    vehicle_id=scenario.vehicle_id,
                    service=scenario.service,
                    state=task.state.value,
                    ticks_used=sdk.engine.now - start,
                    passed=task.state is TaskState.SUCCEEDED,
                )
            )
        return results

    def summary(self, results: list[ScenarioResult]) -> dict:
        passed = sum(1 for r in results if r.passed)
        return {
            "suite": self.name,
            "scenarios": len(results),
            "passed": passed,
            "failed": len(results) - passed,
        }
