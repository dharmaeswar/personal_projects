"""Task-graph planner: heuristic graph search, validation, replanning.

Added for the Multiply Labs Software Engineer, Planning application
(Lever 09a94738-a6cc-443a-82c3-b878d0e1d198). It models the shape of a
planner that schedules steps on shared resources inside strict timing
windows: a process becomes a directed acyclic graph of tasks, a greedy
list scheduler orders ready tasks by critical-path length (a heuristic
search over the graph), a validator checks precedence, resource
collisions and timing windows before anything runs, and a replanner
freezes finished work and reschedules the rest after a delay.

Synthetic demo data only. This is plain heuristic search written from
scratch: no PDDL, no OR-Tools CP-SAT, no robot, simulator, or real
manufacturing process is used or claimed.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Task:
    """One schedulable step on one shared resource.

    Times are plain minutes from plan start. ``latest_finish`` is the
    strict timing window end (None means no window); a plan that
    finishes the task after it is infeasible and must say so.
    """

    task_id: str
    duration: int
    resource: str
    predecessors: tuple = ()
    earliest_start: int = 0
    latest_finish: int | None = None

    def __post_init__(self):
        if self.duration <= 0:
            raise ValueError(f"task {self.task_id}: duration must be positive")
        if self.earliest_start < 0:
            raise ValueError(f"task {self.task_id}: earliest_start must be >= 0")
        if self.latest_finish is not None and self.latest_finish <= self.earliest_start:
            raise ValueError(f"task {self.task_id}: empty timing window")


@dataclass
class Schedule:
    starts: dict = field(default_factory=dict)  # task_id -> start minute
    finishes: dict = field(default_factory=dict)  # task_id -> finish minute
    infeasible: list = field(default_factory=list)  # plain-language reasons

    @property
    def makespan(self) -> int:
        return max(self.finishes.values(), default=0)

    @property
    def feasible(self) -> bool:
        return not self.infeasible


def _index(tasks):
    by_id = {}
    for task in tasks:
        if task.task_id in by_id:
            raise ValueError(f"duplicate task id: {task.task_id}")
        by_id[task.task_id] = task
    for task in tasks:
        for pred in task.predecessors:
            if pred not in by_id:
                raise ValueError(f"task {task.task_id}: unknown predecessor {pred}")
    return by_id


def topological_order(tasks):
    """Kahn's algorithm; raises ValueError naming a cycle member."""
    by_id = _index(tasks)
    indegree = {tid: 0 for tid in by_id}
    successors = {tid: [] for tid in by_id}
    for task in tasks:
        for pred in task.predecessors:
            indegree[task.task_id] += 1
            successors[pred].append(task.task_id)
    ready = sorted(tid for tid, deg in indegree.items() if deg == 0)
    order = []
    while ready:
        tid = ready.pop(0)
        order.append(tid)
        for nxt in sorted(successors[tid]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
        ready.sort()
    if len(order) != len(by_id):
        stuck = sorted(set(by_id) - set(order))
        raise ValueError(f"task graph has a cycle involving: {', '.join(stuck)}")
    return order


def critical_path_lengths(tasks):
    """Longest duration path from each task to the end of the graph.

    This is the heuristic that guides the search: among ready tasks,
    the one on the longest remaining chain is scheduled first.
    """
    by_id = _index(tasks)
    successors = {tid: [] for tid in by_id}
    for task in tasks:
        for pred in task.predecessors:
            successors[pred].append(task.task_id)
    lengths = {}
    for tid in reversed(topological_order(tasks)):
        tail = max((lengths[s] for s in successors[tid]), default=0)
        lengths[tid] = by_id[tid].duration + tail
    return lengths


def schedule(tasks, frozen=None):
    """Greedy list scheduling with one task per resource at a time.

    ``frozen`` maps task_id -> (start, finish) for work already done;
    those tasks keep their times and still block their resource.
    A task that cannot finish inside its timing window is still
    placed (so the rest of the plan is visible) and reported in
    ``infeasible`` in plain words instead of being hidden.
    """
    by_id = _index(tasks)
    topological_order(tasks)  # raises on cycles before any scheduling
    priority = critical_path_lengths(tasks)
    frozen = dict(frozen or {})
    result = Schedule()
    resource_free = {}
    for tid, (start, finish) in frozen.items():
        if tid not in by_id:
            raise ValueError(f"frozen task not in graph: {tid}")
        result.starts[tid] = start
        result.finishes[tid] = finish
        resource = by_id[tid].resource
        resource_free[resource] = max(resource_free.get(resource, 0), finish)

    remaining = [t for t in tasks if t.task_id not in frozen]
    while remaining:
        ready = [t for t in remaining
                 if all(p in result.finishes for p in t.predecessors)]
        if not ready:  # unreachable after the cycle check; fail plainly
            raise ValueError("no schedulable task remains")
        # Heuristic search order: longest critical path first, then
        # earliest window end, then id for determinism.
        ready.sort(key=lambda t: (-priority[t.task_id],
                                  t.latest_finish if t.latest_finish is not None
                                  else float("inf"),
                                  t.task_id))
        task = ready[0]
        start = max(task.earliest_start,
                    resource_free.get(task.resource, 0),
                    max((result.finishes[p] for p in task.predecessors),
                        default=0))
        finish = start + task.duration
        result.starts[task.task_id] = start
        result.finishes[task.task_id] = finish
        resource_free[task.resource] = finish
        if task.latest_finish is not None and finish > task.latest_finish:
            result.infeasible.append(
                f"{task.task_id} finishes at {finish}, after its timing "
                f"window end {task.latest_finish}")
        remaining.remove(task)
    return result


def validate(tasks, sched):
    """Independent plan validator; returns plain-language violations.

    Checks every task is placed exactly once with its real duration,
    precedence holds, no two tasks collide on one resource, and every
    timing window is respected. An empty list means the plan is safe
    to run as far as this model can tell.
    """
    by_id = _index(tasks)
    violations = []
    for tid in sorted(set(by_id) - set(sched.starts)):
        violations.append(f"{tid} is not scheduled")
    for tid in sorted(set(sched.starts) - set(by_id)):
        violations.append(f"{tid} is scheduled but not in the task graph")
    for tid, task in sorted(by_id.items()):
        if tid not in sched.starts:
            continue
        start, finish = sched.starts[tid], sched.finishes.get(tid)
        if finish is None or finish - start != task.duration:
            violations.append(
                f"{tid} runs {start} to {finish}, not its duration "
                f"{task.duration}")
            continue
        if start < task.earliest_start:
            violations.append(
                f"{tid} starts at {start}, before earliest {task.earliest_start}")
        if task.latest_finish is not None and finish > task.latest_finish:
            violations.append(
                f"{tid} finishes at {finish}, after its timing window "
                f"end {task.latest_finish}")
        for pred in task.predecessors:
            if pred in sched.finishes and sched.finishes[pred] > start:
                violations.append(
                    f"{tid} starts at {start} before predecessor {pred} "
                    f"finishes at {sched.finishes[pred]}")
    by_resource = {}
    for tid, task in by_id.items():
        if tid in sched.starts:
            by_resource.setdefault(task.resource, []).append(tid)
    for resource, tids in sorted(by_resource.items()):
        placed = sorted(tids, key=lambda t: sched.starts[t])
        for earlier, later in zip(placed, placed[1:]):
            if sched.finishes[earlier] > sched.starts[later]:
                violations.append(
                    f"collision on {resource}: {earlier} runs to "
                    f"{sched.finishes[earlier]} but {later} starts at "
                    f"{sched.starts[later]}")
    return violations


def replan(tasks, completed, delay_task=None, delay_minutes=0):
    """Recover from a delay without starting over.

    ``completed`` maps task_id -> (start, finish) actually observed.
    A delayed task keeps its observed finish pushed out by
    ``delay_minutes``; every unfinished task is rescheduled around the
    frozen work. Returns (new_schedule, moved) where ``moved`` lists
    task ids whose start changed versus a fresh plan, so a reviewer
    sees exactly what the recovery changed.
    """
    if delay_minutes < 0:
        raise ValueError("delay_minutes must be >= 0")
    frozen = dict(completed)
    if delay_task is not None:
        if delay_task not in frozen:
            raise ValueError(f"delayed task {delay_task} is not completed")
        start, finish = frozen[delay_task]
        frozen[delay_task] = (start, finish + delay_minutes)
    fresh = schedule(tasks)
    recovered = schedule(tasks, frozen=frozen)
    moved = sorted(tid for tid in recovered.starts
                   if tid not in frozen
                   and recovered.starts[tid] != fresh.starts[tid])
    return recovered, moved
