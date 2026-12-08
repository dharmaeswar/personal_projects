"""Feature lifecycle: the state machine from design to release."""

from __future__ import annotations

from dataclasses import dataclass, field

STAGES = ("draft", "design", "build", "test", "review", "released")
ALLOWED = {
    "draft": ("design",),
    "design": ("build", "draft"),
    "build": ("test", "design"),
    "test": ("review", "build"),
    "review": ("released", "test"),
    "released": (),
}


@dataclass
class Feature:
    """One feature moving through the delivery lifecycle."""

    feature_id: str
    title: str
    stage: str = "draft"
    history: list[str] = field(default_factory=list)
    effort_days: int | None = None
    actual_days: int | None = None

    def advance(self, stage: str) -> None:
        """Move to the next stage; anything else is rejected with the reason."""
        if stage not in STAGES:
            raise ValueError(f"unknown stage: {stage}")
        if stage not in ALLOWED[self.stage]:
            raise ValueError(
                f"cannot move {self.feature_id} from {self.stage} to {stage}"
            )
        self.history.append(f"{self.stage} -> {stage}")
        self.stage = stage

    def estimate_variance(self) -> float | None:
        """Actual vs estimate, as a share of the estimate; None without both."""
        if self.effort_days is None or self.actual_days is None:
            return None
        if self.effort_days == 0:
            return None
        return (self.actual_days - self.effort_days) / self.effort_days
