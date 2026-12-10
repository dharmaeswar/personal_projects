"""Transport network design automation and workflow orchestration.

Models the workflow a transport automation team runs: a network design
(intent) is validated, turned into an ordered provisioning workflow with
idempotency keys and rollback actions, executed against a simulated
device inventory with retries on transient failures, and rolled back in
reverse order on a permanent failure. Every run emits an audit log and
observability metrics.

All data is synthetic. No real network, device, carrier, or production
system is involved, and no device is ever contacted.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

REDUNDANCY_MODES = ("none", "1+1", "diverse")
MAX_BANDWIDTH_GBPS = 400.0
STEP_NAMES = (
    "validate_design",
    "reserve_capacity",
    "provision_links",
    "configure_qos",
    "verify_telemetry",
    "activate_service",
)


@dataclass(frozen=True)
class TransportDesign:
    """One transport service design (the automation input / intent)."""

    design_id: str
    site_a: str
    site_b: str
    bandwidth_gbps: float
    vlan: int
    latency_budget_ms: float
    redundancy: str = "1+1"


@dataclass(frozen=True)
class WorkflowStep:
    name: str
    idempotency_key: str
    rollback_action: str


@dataclass
class RunResult:
    design_id: str
    status: str  # completed | rolled_back | rejected | dry_run
    completed_steps: list[str] = field(default_factory=list)
    rolled_back_steps: list[str] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    audit_log: list[str] = field(default_factory=list)


def validate_design(design: TransportDesign) -> list[str]:
    """Return design validation errors; empty list means valid."""
    errors: list[str] = []
    if not design.design_id.strip():
        errors.append("design_id is required")
    if not design.site_a.strip() or not design.site_b.strip():
        errors.append("both sites are required")
    elif design.site_a == design.site_b:
        errors.append("site_a and site_b must differ")
    if not 0 < design.bandwidth_gbps <= MAX_BANDWIDTH_GBPS:
        errors.append(
            f"bandwidth_gbps must be in (0, {MAX_BANDWIDTH_GBPS:g}]")
    if not 1 <= design.vlan <= 4094:
        errors.append("vlan must be in 1..4094")
    if design.latency_budget_ms <= 0:
        errors.append("latency_budget_ms must be positive")
    if design.redundancy not in REDUNDANCY_MODES:
        errors.append(f"redundancy must be one of {REDUNDANCY_MODES}")
    return errors


def required_capacity_gbps(design: TransportDesign) -> float:
    """Capacity to reserve; redundant designs reserve a second path."""
    factor = 1.0 if design.redundancy == "none" else 2.0
    return design.bandwidth_gbps * factor


def check_capacity(design: TransportDesign,
                   inventory: dict[tuple[str, str], float]) -> list[str]:
    """Check the site-pair link inventory can carry the design."""
    key = tuple(sorted((design.site_a, design.site_b)))
    normalized = {tuple(sorted(k)): v for k, v in inventory.items()}
    available = normalized.get(key)
    if available is None:
        return [f"no transport link inventoried for {key[0]}-{key[1]}"]
    needed = required_capacity_gbps(design)
    if needed > available:
        return [f"insufficient capacity on {key[0]}-{key[1]}: "
                f"need {needed:g} Gbps, have {available:g} Gbps"]
    return []


def plan_workflow(design: TransportDesign) -> list[WorkflowStep]:
    """Ordered provisioning steps, each idempotent with a rollback."""
    steps = []
    for name in STEP_NAMES:
        digest = hashlib.sha256(
            f"{design.design_id}:{name}".encode()).hexdigest()[:16]
        steps.append(WorkflowStep(
            name=name,
            idempotency_key=f"{design.design_id}-{name}-{digest}",
            rollback_action=f"undo_{name}",
        ))
    return steps


class TransientStepError(Exception):
    """A retryable provisioning failure (timeout, device busy)."""


class PermanentStepError(Exception):
    """A non-retryable provisioning failure (rejected config)."""


class TransportOrchestrator:
    """Executes design workflows against a simulated inventory.

    `fail_plan` maps a step name to the number of transient failures to
    inject before it succeeds, or -1 for a permanent failure. It exists
    so retry and rollback behaviour is testable without real devices.
    Completed design ids are remembered: re-running one is a no-op
    replay, which is what the idempotency keys guarantee downstream.
    """

    def __init__(self, inventory: dict[tuple[str, str], float],
                 max_retries: int = 3):
        self.inventory = {tuple(sorted(k)): v for k, v in inventory.items()}
        self.max_retries = max_retries
        self._completed: dict[str, RunResult] = {}
        self.metrics = {"runs": 0, "completed": 0, "rolled_back": 0,
                        "rejected": 0, "retries": 0, "replays": 0}

    def run(self, design: TransportDesign,
            fail_plan: dict[str, int] | None = None,
            dry_run: bool = False) -> RunResult:
        fail_plan = fail_plan or {}
        if design.design_id in self._completed:
            self.metrics["replays"] += 1
            return self._completed[design.design_id]

        result = RunResult(design_id=design.design_id, status="rejected")
        errors = validate_design(design) + (
            check_capacity(design, self.inventory)
            if not validate_design(design) else [])
        if errors:
            result.errors = errors
            result.audit_log.append(f"rejected: {'; '.join(errors)}")
            self.metrics["runs"] += 1
            self.metrics["rejected"] += 1
            return result

        steps = plan_workflow(design)
        if dry_run:
            result.status = "dry_run"
            result.audit_log = [
                f"plan {s.name} key={s.idempotency_key} "
                f"rollback={s.rollback_action}" for s in steps]
            return result

        self.metrics["runs"] += 1
        for step in steps:
            injected = fail_plan.get(step.name, 0)
            attempt = 0
            while True:
                attempt += 1
                result.attempts[step.name] = attempt
                try:
                    if injected == -1:
                        raise PermanentStepError(
                            f"{step.name}: device rejected configuration")
                    if attempt <= injected:
                        raise TransientStepError(
                            f"{step.name}: device timeout")
                    break
                except TransientStepError as exc:
                    if attempt > self.max_retries:
                        return self._rollback(result, steps, str(exc))
                    self.metrics["retries"] += 1
                    result.audit_log.append(
                        f"retry {step.name} after attempt {attempt}: {exc}")
                except PermanentStepError as exc:
                    return self._rollback(result, steps, str(exc))
            result.completed_steps.append(step.name)
            result.audit_log.append(
                f"completed {step.name} key={step.idempotency_key}")

        result.status = "completed"
        self.metrics["completed"] += 1
        self._completed[design.design_id] = result
        return result

    def _rollback(self, result: RunResult, steps: list[WorkflowStep],
                  error: str) -> RunResult:
        result.status = "rolled_back"
        result.errors.append(error)
        done = [s for s in steps if s.name in result.completed_steps]
        for step in reversed(done):
            result.rolled_back_steps.append(step.name)
            result.audit_log.append(f"rollback {step.rollback_action}")
        self.metrics["rolled_back"] += 1
        return result

    def observability_summary(self) -> dict[str, float | int]:
        """Run metrics an operations dashboard would chart."""
        runs = self.metrics["runs"]
        return {
            **self.metrics,
            "success_rate": round(
                self.metrics["completed"] / runs, 3) if runs else 0.0,
        }
