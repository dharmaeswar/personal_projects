"""Run the agile pilot delivery: backlog, sprints, scope, escalations.

The strategist drives the FDE build team through an agile process, manages
stakeholder communications, and acts as escalation manager. Scope changes
are explicit and logged — a pilot that quietly grows is a pilot that never
lands.
"""

from dataclasses import dataclass, field


@dataclass
class BacklogItem:
    title: str
    story_points: int
    priority: int  # 1 = highest
    status: str = "todo"  # todo | doing | done | blocked

    def __post_init__(self):
        if self.story_points < 0:
            raise ValueError("story points must be non-negative")
        if self.status not in ("todo", "doing", "done", "blocked"):
            raise ValueError(f"unknown status: {self.status}")


@dataclass
class Escalation:
    description: str
    owner: str
    raised_by: str
    resolved: bool = False
    resolution: str = ""


@dataclass
class Pilot:
    name: str
    sprint_length_weeks: int = 2
    backlog: list = field(default_factory=list)
    escalations: list = field(default_factory=list)
    scope_changes: list = field(default_factory=list)

    def add_item(self, item: BacklogItem) -> None:
        self.backlog.append(item)

    def add_scope_change(self, change: str, approved: bool) -> None:
        self.scope_changes.append({"change": change, "approved": approved})

    def raise_escalation(self, esc: Escalation) -> None:
        self.escalations.append(esc)

    def resolve_escalation(self, index: int, resolution: str) -> None:
        esc = self.escalations[index]
        esc.resolved = True
        esc.resolution = resolution

    @property
    def total_points(self) -> int:
        return sum(i.story_points for i in self.backlog)

    @property
    def done_points(self) -> int:
        return sum(i.story_points for i in self.backlog if i.status == "done")

    @property
    def progress_pct(self) -> float:
        if self.total_points == 0:
            return 0.0
        return round(100.0 * self.done_points / self.total_points, 1)

    @property
    def open_escalations(self) -> list:
        return [e for e in self.escalations if not e.resolved]

    @property
    def blocked_items(self) -> list:
        return [i for i in self.backlog if i.status == "blocked"]

    def sprint_plan(self, velocity: int) -> list:
        """Pick the highest-priority items that fit one sprint's velocity."""
        ready = sorted(
            (i for i in self.backlog if i.status == "todo"),
            key=lambda i: i.priority,
        )
        plan, used = [], 0
        for item in ready:
            if used + item.story_points <= velocity:
                plan.append(item)
                used += item.story_points
        return plan
