"""Release trains for Terminal-style artifacts: SDKs, Android apps, firmware.

A release train moves one versioned artifact through staged rollout
(1% -> 10% -> 50% -> 100%) behind gates: the build must be green, test
stability must be within its flaky budget, and no incident may be open
for the artifact. A failed gate halts the train — it never advances
silently — and a halted or bad release rolls back to the previous
version. Release velocity (releases per week, mean days between
releases, mean time from build-ready to full rollout) is computed from
release history, so a team can see whether its tooling is actually
making releases faster.

Everything is local and deterministic: versions, gate results and
timestamps are supplied by the caller; no registry, store or device
fleet is contacted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Artifact kinds a Terminal release train ships.
ARTIFACT_KINDS = ("sdk", "android-app", "firmware")

# Staged rollout percentages, in order. A train only ever moves forward.
ROLLOUT_STAGES = (1, 10, 50, 100)


@dataclass
class Release:
    """One versioned artifact on the train.

    ``kind`` is one of ARTIFACT_KINDS; ``version`` is a plain version
    string (for example "2.14.0"); ``previous_version`` is the version
    a rollback returns to, or None for a first release.
    """

    name: str
    kind: str
    version: str
    previous_version: str | None = None

    def __post_init__(self):
        if self.kind not in ARTIFACT_KINDS:
            raise ValueError(
                f"{self.name}: unknown artifact kind {self.kind!r} "
                f"(expected one of {', '.join(ARTIFACT_KINDS)})"
            )
        if not self.version:
            raise ValueError(f"{self.name}: version must not be empty")


@dataclass
class ReleaseTrain:
    """A staged rollout for one release, with gates at every stage.

    ``flaky_budget`` is the most quarantined flaky tests a stage may
    carry and still advance. ``gates`` records each gate check as
    ``{"stage": int, "passed": bool, "reasons": [...]}``.
    """

    release: Release
    flaky_budget: int = 0
    stage_index: int = -1  # -1 = not started; index into ROLLOUT_STAGES
    halted: bool = False
    rolled_back: bool = False
    gates: list = field(default_factory=list)

    @property
    def stage(self):
        """Current rollout percentage, or 0 before the train starts."""
        if self.stage_index < 0:
            return 0
        return ROLLOUT_STAGES[self.stage_index]

    @property
    def fully_rolled_out(self):
        return self.stage == 100

    def check_gates(self, build_green, flaky_count, open_incidents):
        """Check the gates for the next stage.

        Returns ``{"passed": bool, "reasons": [...]}`` and records the
        check. A reason is named for every failed gate so a halt is
        always explainable; nothing is guessed from a missing input.
        """
        reasons = []
        if not build_green:
            reasons.append("build is not green")
        if flaky_count > self.flaky_budget:
            reasons.append(
                f"{flaky_count} flaky tests exceed budget of "
                f"{self.flaky_budget}"
            )
        if open_incidents:
            reasons.append(f"{open_incidents} open incident(s) for "
                           f"{self.release.name}")
        result = {"stage": self._next_stage(), "passed": not reasons,
                  "reasons": reasons}
        self.gates.append(result)
        return result

    def _next_stage(self):
        if self.stage_index + 1 >= len(ROLLOUT_STAGES):
            return 100
        return ROLLOUT_STAGES[self.stage_index + 1]

    def advance(self, build_green, flaky_count, open_incidents):
        """Advance one rollout stage if the gates pass.

        Returns ``{"status": "advanced" | "halted" | "complete" |
        "rolled-back", "stage": int, "reasons": [...]}``. A halted
        train refuses to advance until it is rolled back; a fully
        rolled-out train stays complete.
        """
        if self.rolled_back:
            return {"status": "rolled-back", "stage": 0,
                    "reasons": ["release was rolled back"]}
        if self.halted:
            return {"status": "halted", "stage": self.stage,
                    "reasons": ["train halted: resolve the failed gate "
                                "and roll back or restart"]}
        if self.fully_rolled_out:
            return {"status": "complete", "stage": 100, "reasons": []}
        check = self.check_gates(build_green, flaky_count, open_incidents)
        if not check["passed"]:
            self.halted = True
            return {"status": "halted", "stage": self.stage,
                    "reasons": check["reasons"]}
        self.stage_index += 1
        status = "complete" if self.fully_rolled_out else "advanced"
        return {"status": status, "stage": self.stage, "reasons": []}

    def rollback(self):
        """Roll back to the previous version.

        Returns the version rolled back to, or None when there is no
        previous version. The train stops at 0% and cannot advance.
        """
        self.rolled_back = True
        self.halted = False
        self.stage_index = -1
        return self.release.previous_version


def release_velocity(history):
    """Release-velocity metrics from release history.

    ``history`` is a list of ``{"version": str, "ready_day": int,
    "full_rollout_day": int}`` in release order, where days are day
    numbers on one clock. Returns ``{"releases": n, "releases_per_week":
    float, "mean_days_between_releases": float | None,
    "mean_days_ready_to_full_rollout": float | None}``. A single
    release has no gap between releases, so that field is None rather
    than a made-up number.
    """
    if not history:
        return {"releases": 0, "releases_per_week": 0.0,
                "mean_days_between_releases": None,
                "mean_days_ready_to_full_rollout": None}
    gaps = [history[i + 1]["ready_day"] - history[i]["ready_day"]
            for i in range(len(history) - 1)]
    span = history[-1]["ready_day"] - history[0]["ready_day"]
    per_week = (len(history) / (span / 7.0)) if span > 0 else float(len(history))
    rollouts = [h["full_rollout_day"] - h["ready_day"] for h in history]
    return {
        "releases": len(history),
        "releases_per_week": round(per_week, 2),
        "mean_days_between_releases": (
            round(sum(gaps) / len(gaps), 2) if gaps else None
        ),
        "mean_days_ready_to_full_rollout": round(
            sum(rollouts) / len(rollouts), 2
        ),
    }
