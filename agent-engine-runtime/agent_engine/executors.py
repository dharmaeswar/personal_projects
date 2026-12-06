"""Execution environments: local, headless cloud, and custom executors.

The Agent Engine JD calls for "consistently excellent experiences across
local execution, headless cloud, custom executors, and other environments
through sound system design and flexible abstractions". This module is
that abstraction: one `Executor` interface, a local in-process executor,
a headless executor that refuses interactive steps (headless runs have
no user present to answer a prompt), and a registry where a deployment
plugs in its own custom executor by name. Everything here is local and
simulated — the headless executor runs in a worker thread, not on a
remote machine — but the interface and the guarantees are the real ones:
the same task, the same budgets and retries, a different environment.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

from .runtime import AgentRuntime, AgentTask, RunResult, StepResult


class Executor:
    """One execution environment. Subclass and implement `execute`."""

    name: str = "base"
    kind: str = "base"  # "local" | "headless" | "custom"

    def execute(self, task: AgentTask, runtime: AgentRuntime) -> RunResult:
        raise NotImplementedError


class LocalExecutor(Executor):
    """In-process execution: the agent runs where the caller runs."""

    name = "local"
    kind = "local"

    def execute(self, task: AgentTask, runtime: AgentRuntime) -> RunResult:
        result = runtime.run(task)
        result.environment = "local"
        return result


class HeadlessExecutor(Executor):
    """Simulated headless/cloud execution.

    Runs the task in a worker thread (no interactive session). Steps
    marked interactive are skipped, not run: a headless run has nobody
    to answer a prompt, so an interactive step can never succeed there.
    Skipped steps are recorded in the trace so the caller can see
    exactly what did not run and why.
    """

    name = "headless"
    kind = "headless"

    def __init__(self, max_workers: int = 2):
        self.max_workers = max_workers

    def execute(self, task: AgentTask, runtime: AgentRuntime) -> RunResult:
        interactive = [s for s in task.steps if s.interactive]
        if interactive:
            runnable = [s for s in task.steps if not s.interactive]
            skipped_names = {s.name for s in interactive}
            headless_task = AgentTask(
                name=task.name, steps=runnable,
                max_steps=task.max_steps, context=dict(task.context),
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                partial = pool.submit(runtime.run, headless_task).result()
            by_name = {s.name: s for s in partial.steps}
            merged: List[StepResult] = []
            for step in task.steps:
                if step.name in skipped_names:
                    merged.append(StepResult(
                        name=step.name, status="skipped",
                        error="interactive step not allowed in headless execution",
                    ))
                else:
                    merged.append(by_name[step.name])
            result = RunResult(
                agent_name=task.name, status=partial.status,
                steps=merged, elapsed_seconds=partial.elapsed_seconds,
            )
            result.environment = "headless"
            return result
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(runtime.run, task).result()
        result.environment = "headless"
        return result


class ExecutorRegistry:
    """Named executors: register a custom executor, look it up by name."""

    def __init__(self):
        self._executors: Dict[str, Executor] = {}
        self.register(LocalExecutor())
        self.register(HeadlessExecutor())

    def register(self, executor: Executor) -> None:
        if executor.name in self._executors:
            raise ValueError(f"executor {executor.name!r} already registered")
        self._executors[executor.name] = executor

    def get(self, name: str) -> Executor:
        try:
            return self._executors[name]
        except KeyError:
            raise ValueError(f"unknown executor {name!r}") from None

    def names(self) -> List[str]:
        return sorted(self._executors)


def run_on_executor(task: AgentTask, executor: Executor,
                    runtime: Optional[AgentRuntime] = None) -> RunResult:
    """Run one task under the given executor (default runtime if none)."""
    return executor.execute(task, runtime or AgentRuntime())
