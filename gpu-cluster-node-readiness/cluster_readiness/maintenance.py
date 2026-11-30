"""Coordinated maintenance-window planning for HPC operations.

Mirrors the Jump Trading HPC Operations Engineer duty to take part in
large, coordinated maintenance operations during evenings and weekends —
specifically a maintenance window of either Friday evening or Saturday
morning. A window is a plain plan: which day, when it starts, how long
it runs, and which nodes it covers. The planner checks the window
against that rule, then works out the drain order for the covered nodes
from a cluster snapshot: nodes already down or drained need no drain,
nodes with running jobs must have those jobs drained first, and idle
nodes drain first. Nothing here touches a real scheduler or a real node.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .node import ClusterSnapshot

# The only windows the role allows: Friday evening (from 17:00) or
# Saturday morning (ending by 12:00).
FRIDAY_EVENING_START_HOUR = 17
SATURDAY_MORNING_END_HOUR = 12


@dataclass
class MaintenanceWindow:
    """One planned maintenance window."""

    day: str  # "Friday" or "Saturday"
    start_hour: int  # 24-hour clock, local time
    duration_hours: int
    nodes: list[str] = field(default_factory=list)
    description: str = ""

    @property
    def end_hour(self) -> int:
        return self.start_hour + self.duration_hours

    def rule_problems(self) -> list[str]:
        """Problems with this window against the Friday-evening /
        Saturday-morning rule. Empty means the window is allowed."""
        problems: list[str] = []
        if self.day == "Friday":
            if self.start_hour < FRIDAY_EVENING_START_HOUR:
                problems.append(
                    "Friday window must start at or after "
                    f"{FRIDAY_EVENING_START_HOUR}:00"
                )
        elif self.day == "Saturday":
            if self.end_hour > SATURDAY_MORNING_END_HOUR:
                problems.append(
                    "Saturday window must end by "
                    f"{SATURDAY_MORNING_END_HOUR}:00"
                )
        else:
            problems.append(
                f"maintenance windows are Friday evening or Saturday "
                f"morning, not {self.day}"
            )
        if self.duration_hours <= 0:
            problems.append("duration must be positive")
        return problems

    def is_allowed(self) -> bool:
        return not self.rule_problems()


@dataclass
class DrainStep:
    """One node in the drain plan, with why it is where it is."""

    node: str
    action: str  # "drain" | "skip" | "drain-jobs-first"
    reason: str


def plan_drain(
    snapshot: ClusterSnapshot, window: MaintenanceWindow
) -> list[DrainStep]:
    """Order the drain for the window's nodes from a cluster snapshot.

    Idle nodes drain first (nothing running), then allocated nodes whose
    jobs must be drained first, then the nodes that need no drain at all
    (already down or drained). A node named in the window but missing
    from the snapshot is reported, never silently dropped.
    """
    by_name = {n.name: n for n in snapshot.nodes}
    steps: list[DrainStep] = []
    for name in window.nodes:
        node = by_name.get(name)
        if node is None:
            steps.append(DrainStep(
                name, "skip", "node not in snapshot — check the name",
            ))
        elif node.state in ("down", "drained"):
            steps.append(DrainStep(
                name, "skip",
                f"already {node.state} — no drain needed",
            ))
        elif node.state == "allocated" and node.running_jobs > 0:
            steps.append(DrainStep(
                name, "drain-jobs-first",
                f"{node.running_jobs} running job(s) must drain first",
            ))
        else:
            steps.append(DrainStep(
                name, "drain", "idle — drain immediately",
            ))
    order = {"drain": 0, "drain-jobs-first": 1, "skip": 2}
    return sorted(steps, key=lambda s: order[s.action])


def render_window_plan(
    window: MaintenanceWindow, steps: list[DrainStep]
) -> str:
    """Render the window and its drain plan as plain text."""
    lines = [
        f"Maintenance window: {window.day} "
        f"{window.start_hour:02d}:00–{window.end_hour:02d}:00 "
        f"({window.duration_hours}h)",
    ]
    if window.description:
        lines.append(f"Purpose: {window.description}")
    problems = window.rule_problems()
    if problems:
        lines.append("Window rule problems:")
        for problem in problems:
            lines.append(f"- {problem}")
    lines.append("Drain plan:")
    if not steps:
        lines.append("- No nodes in this window.")
    for step in steps:
        lines.append(f"- [{step.action}] {step.node}: {step.reason}")
    lines.append("")
    return "\n".join(lines)
