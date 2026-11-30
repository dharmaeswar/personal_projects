"""Developer feedback loop: what engineers thought of the agents' work.

An agentic platform only earns trust if the team can see whether its
suggestions actually help. After each stage, the engineer records what
happened to the agent's output — accepted as-is, edited first, or rejected
— plus a rating and short tags for what went wrong or right. The log rolls
up into an acceptance rate per stage and a lessons-learned list: tags that
keep recurring become documented guidance for the team, which is exactly
the adoption loop a developer-tooling team needs.

All feedback here is recorded through this module's own API; the demo seeds
a small set of records so the roll-up can be inspected end to end. Nothing
here claims real developer data — the seeded records are labelled as demo
data in run_demo.py.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

OUTCOMES = ("accepted", "edited", "rejected")


@dataclass
class Feedback:
    """One engineer's verdict on one stage's output for one ticket."""

    ticket_id: str
    stage: str
    outcome: str  # accepted | edited | rejected
    tool: str = ""  # coding assistant used, e.g. "copilot", "claude-code", "cursor"
    rating: int | None = None  # 1-5, optional
    note: str = ""
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.ticket_id.strip():
            raise ValueError("ticket_id must not be empty")
        if not self.stage.strip():
            raise ValueError("stage must not be empty")
        if self.outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}, got {self.outcome!r}")
        if self.rating is not None and not 1 <= self.rating <= 5:
            raise ValueError(f"rating must be 1-5, got {self.rating!r}")
        self.tags = [t.strip().lower() for t in self.tags if t.strip()]


class FeedbackLog:
    """In-memory log of developer feedback, with roll-ups."""

    def __init__(self) -> None:
        self.records: list[Feedback] = []

    def record(self, feedback: Feedback) -> None:
        self.records.append(feedback)

    def acceptance_rate(self, stage: str | None = None) -> float:
        """Share of records accepted as-is (optionally for one stage)."""
        subset = [r for r in self.records if stage is None or r.stage == stage]
        if not subset:
            return 0.0
        accepted = sum(1 for r in subset if r.outcome == "accepted")
        return round(accepted / len(subset), 3)

    def outcome_counts(self, stage: str | None = None) -> dict[str, int]:
        subset = [r for r in self.records if stage is None or r.stage == stage]
        counts = Counter(r.outcome for r in subset)
        return {outcome: counts.get(outcome, 0) for outcome in OUTCOMES}

    def average_rating(self, stage: str | None = None) -> float | None:
        ratings = [r.rating for r in self.records
                   if r.rating is not None and (stage is None or r.stage == stage)]
        if not ratings:
            return None
        return round(sum(ratings) / len(ratings), 2)

    def lessons_learned(self, min_occurrences: int = 2) -> list[dict]:
        """Recurring tags, with the stages they came from.

        A tag becomes a lesson only when it recurs (default: at least twice),
        so one-off complaints do not become team guidance. Lessons are
        ordered by frequency, then alphabetically.
        """
        tag_stages: dict[str, set[str]] = defaultdict(set)
        tag_counts: Counter[str] = Counter()
        for record in self.records:
            for tag in record.tags:
                tag_counts[tag] += 1
                tag_stages[tag].add(record.stage)
        lessons = [
            {
                "tag": tag,
                "occurrences": count,
                "stages": sorted(tag_stages[tag]),
            }
            for tag, count in tag_counts.items()
            if count >= min_occurrences
        ]
        lessons.sort(key=lambda lesson: (-lesson["occurrences"], lesson["tag"]))
        return lessons

    def summary(self) -> dict:
        stages = sorted({r.stage for r in self.records})
        return {
            "total_feedback": len(self.records),
            "acceptance_rate": self.acceptance_rate(),
            "outcome_counts": self.outcome_counts(),
            "average_rating": self.average_rating(),
            "acceptance_rate_by_stage": {
                stage: self.acceptance_rate(stage) for stage in stages
            },
            "lessons_learned": self.lessons_learned(),
        }


def feedback_markdown(log: FeedbackLog) -> str:
    """Markdown roll-up for the dashboard: acceptance, ratings, lessons."""
    summary = log.summary()
    lines = [
        "## Developer feedback",
        "",
        f"- Feedback records: {summary['total_feedback']} "
        f"(acceptance rate {summary['acceptance_rate']:.0%})",
    ]
    if summary["average_rating"] is not None:
        lines.append(f"- Average rating: {summary['average_rating']:.2f} / 5")
    lines.append("")
    lines.append("### Acceptance rate by stage")
    for stage, rate in sorted(summary["acceptance_rate_by_stage"].items()):
        lines.append(f"- {stage}: {rate:.0%}")
    lines.append("")
    lines.append("### Lessons learned (recurring tags)")
    if summary["lessons_learned"]:
        for lesson in summary["lessons_learned"]:
            stages = ", ".join(lesson["stages"])
            lines.append(
                f"- {lesson['tag']} — seen {lesson['occurrences']}x "
                f"({stages})"
            )
    else:
        lines.append("- No tag has recurred yet — no lessons recorded.")
    return "\n".join(lines) + "\n"
