"""Durable workflow orchestration.

A workflow is a list of steps, each calling a tool or an agent. The engine
runs steps in order, retries a failing step up to its max_retries, and
checkpoints every completed step to the run store. If a step exhausts its
retries the workflow fails and compensating tools run for earlier steps
that declared one (in reverse order). ``resume`` re-runs only the steps
that have not yet succeeded, using the same run id — the defining property
of a durable workflow.
"""
from __future__ import annotations

from .models import Run, StepResult, Workflow
from .store import RunStore


class WorkflowError(ValueError):
    pass


class WorkflowEngine:
    def __init__(self, store: RunStore, step_runner) -> None:
        """step_runner(step, context) -> str: executes one step, raises on failure."""
        self._store = store
        self._run_step = step_runner

    def _execute(self, workflow: Workflow, run: Run, context: dict,
                 skip: set[str]) -> Run:
        completed: list[str] = []
        for step in workflow.steps:
            if step.name in skip:
                completed.append(step.name)
                continue
            result = StepResult(step_name=step.name, status="failed")
            output = ""
            for attempt in range(1, step.max_retries + 1):
                try:
                    output = self._run_step(step, context)
                    result = StepResult(step_name=step.name, status="succeeded",
                                        output=output, attempts=attempt)
                    break
                except Exception as exc:  # noqa: BLE001 - retry then record
                    output = str(exc)
                    result = StepResult(step_name=step.name, status="failed",
                                        output=output, attempts=attempt)
            self._store.save_step(run.run_id, step.name, result.status,
                                  result.output, result.attempts)
            run.steps.append(result)
            if result.status != "succeeded":
                self._compensate(workflow, completed, context, run)
                run.status = "failed"
                self._store.save_run(run.run_id, run.kind, run.target_id,
                                     run.tenant, run.status, run.answer)
                return run
            completed.append(step.name)
        run.status = "succeeded"
        run.answer = f"Workflow {workflow.workflow_id} completed {len(workflow.steps)} steps."
        self._store.save_run(run.run_id, run.kind, run.target_id,
                             run.tenant, run.status, run.answer)
        return run

    def _compensate(self, workflow: Workflow, completed: list[str],
                    context: dict, run: Run) -> None:
        by_name = {s.name: s for s in workflow.steps}
        for name in reversed(completed):
            step = by_name[name]
            if not step.compensate_with:
                continue
            try:
                self._run_step(
                    type(step)(name=f"compensate:{name}", kind="tool",
                             target=step.compensate_with), context)
                run.steps.append(StepResult(step_name=f"compensate:{name}",
                                            status="compensated"))
            except Exception as exc:  # noqa: BLE001 - record, keep compensating
                run.steps.append(StepResult(step_name=f"compensate:{name}",
                                            status="failed", output=str(exc)))

    def run(self, workflow: Workflow, run_id: str, context: dict | None = None) -> Run:
        if not workflow.steps:
            raise WorkflowError(f"workflow {workflow.workflow_id!r} has no steps")
        run = Run(run_id=run_id, kind="workflow", target_id=workflow.workflow_id,
                  tenant=workflow.tenant)
        self._store.save_run(run_id, "workflow", workflow.workflow_id,
                             workflow.tenant, "running")
        return self._execute(workflow, run, context or {}, set())

    def resume(self, workflow: Workflow, run_id: str,
               context: dict | None = None) -> Run:
        saved = self._store.load_run(run_id)
        if saved is None:
            raise WorkflowError(f"no saved run {run_id!r} to resume")
        if saved["status"] == "succeeded":
            raise WorkflowError(f"run {run_id!r} already succeeded")
        skip = set(self._store.completed_steps(run_id))
        run = Run(run_id=run_id, kind="workflow", target_id=workflow.workflow_id,
                  tenant=workflow.tenant, status="resumed")
        for step_data in saved["steps"]:
            if step_data["step_name"] in skip:
                run.steps.append(StepResult(**step_data))
        return self._execute(workflow, run, context or {}, skip)
