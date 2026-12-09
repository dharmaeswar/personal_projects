"""AI governance checkpoints inside the development pipeline.

The AI Rigor side of a governance team: high-level AI ethics principles
(fairness, transparency, accountability, robustness, privacy) turned into
enforceable, automated checkpoints that run at each stage of the AI
lifecycle, with governance validation tollgates a model must pass before
it moves on, and KPI tracking on how the pipeline is doing.

A checkpoint only passes on evidence. A missing check, an unrecorded
version, or a broken lineage link fails the checkpoint — nothing here
passes by default, because an unrun governance check must never read as
a clean bill of health.

All data is synthetic and seeded. Nothing here is a claim about any
real institution, model, or pipeline.
"""

from dataclasses import dataclass, field

# The ethics principles from the governance charter, in the order the
# duties list them. Every checkpoint traces to exactly one principle.
PRINCIPLES = (
    "fairness",
    "transparency",
    "accountability",
    "robustness",
    "privacy",
)

# Lifecycle stages a model passes through, in order. A tollgate sits at
# the end of each stage: the model only advances when its stage passes.
LIFECYCLE_STAGES = (
    "data",
    "training",
    "validation",
    "deployment",
    "monitoring",
)


@dataclass(frozen=True)
class Checkpoint:
    """One automated governance checkpoint in the pipeline."""

    checkpoint_id: str
    stage: str
    principle: str
    name: str
    required: bool = True

    def __post_init__(self):
        if self.stage not in LIFECYCLE_STAGES:
            raise ValueError(f"unknown lifecycle stage: {self.stage}")
        if self.principle not in PRINCIPLES:
            raise ValueError(f"unknown ethics principle: {self.principle}")


# The checkpoint catalogue: what the pipeline enforces at each stage.
# Evidence keys are the field names a model record must supply; a
# checkpoint passes only when its evidence is present and truthy.
CHECKPOINTS = (
    Checkpoint("data-lineage-recorded", "data", "accountability",
               "Data lineage recorded for every input dataset"),
    Checkpoint("data-version-pinned", "data", "accountability",
               "Dataset version pinned, not a floating latest"),
    Checkpoint("data-sensitive-inventory", "data", "fairness",
               "Sensitive-attribute inventory recorded for the data"),
    Checkpoint("data-provenance-documented", "data", "privacy",
               "Data provenance and consent basis documented"),
    Checkpoint("train-model-versioned", "training", "accountability",
               "Model version recorded with its training config"),
    Checkpoint("train-seed-recorded", "training", "transparency",
               "Random seed and hyperparameters recorded for reruns"),
    Checkpoint("val-fairness-metrics", "validation", "fairness",
               "Fairness metrics computed across the sensitive groups"),
    Checkpoint("val-robustness-stress", "validation", "robustness",
               "Robustness stress test run on perturbed inputs"),
    Checkpoint("val-explainability-artifact", "validation", "transparency",
               "Explainability artifact attached to the validation run"),
    Checkpoint("val-independent-signoff", "validation", "accountability",
               "Independent validation sign-off recorded", required=False),
    Checkpoint("deploy-human-oversight", "deployment", "accountability",
               "Human-oversight gate configured for material outputs"),
    Checkpoint("deploy-rollback-plan", "deployment", "robustness",
               "Rollback plan present before the model goes live"),
    Checkpoint("monitor-drift-thresholds", "monitoring", "robustness",
               "Drift thresholds set and wired to alerting"),
    Checkpoint("monitor-revalidation-scheduled", "monitoring", "accountability",
               "Periodic re-validation scheduled with a named owner"),
)

CHECKPOINT_IDS = tuple(c.checkpoint_id for c in CHECKPOINTS)
CHECKPOINTS_BY_STAGE = {
    stage: [c for c in CHECKPOINTS if c.stage == stage]
    for stage in LIFECYCLE_STAGES
}


@dataclass
class ModelVersion:
    """One versioned model moving through the governed pipeline."""

    model_id: str
    version: str
    dataset_version: str
    lineage: list = field(default_factory=list)
    submitted_day: int = 0
    passed_day: int | None = None
    evidence: dict = field(default_factory=dict)

    def evaluate_checkpoints(self, stage=None):
        """Pass/fail per checkpoint, from the evidence on record.

        ``stage`` limits the run to one lifecycle stage; without it
        every checkpoint is evaluated. A checkpoint with no evidence,
        or evidence that is falsy, fails — it is never assumed passed.
        """
        selected = CHECKPOINTS if stage is None else CHECKPOINTS_BY_STAGE[stage]
        results = {}
        for checkpoint in selected:
            results[checkpoint.checkpoint_id] = bool(
                self.evidence.get(checkpoint.checkpoint_id, False)
            )
        return results

    def evaluate_tollgate(self, stage):
        """Governance validation tollgate for one lifecycle stage.

        The model passes the tollgate only when every REQUIRED
        checkpoint for the stage passes. Optional checkpoints are
        reported but cannot block the gate. Returns a dict with the
        pass flag and the list of blocking (failed, required)
        checkpoint ids.
        """
        results = self.evaluate_checkpoints(stage=stage)
        blocking = [
            c.checkpoint_id
            for c in CHECKPOINTS_BY_STAGE[stage]
            if c.required and not results[c.checkpoint_id]
        ]
        return {
            "model_id": self.model_id,
            "version": self.version,
            "stage": stage,
            "passed": not blocking,
            "blocking": blocking,
            "optional_failed": [
                c.checkpoint_id
                for c in CHECKPOINTS_BY_STAGE[stage]
                if not c.required and not results[c.checkpoint_id]
            ],
        }

    def evaluate_all_tollgates(self):
        """Tollgate result for every lifecycle stage, in order."""
        return {stage: self.evaluate_tollgate(stage) for stage in LIFECYCLE_STAGES}

    def fully_governed(self):
        """True only when every stage tollgate passes."""
        return all(
            self.evaluate_tollgate(stage)["passed"] for stage in LIFECYCLE_STAGES
        )

    def check_lineage(self, known_versions):
        """Verify the model's lineage chain resolves to known versions.

        ``known_versions`` maps (model_id, version) pairs — or plain
        dataset version strings — to anything truthy. Every lineage
        entry must resolve; an unresolvable entry is a broken link and
        is reported by id, never silently dropped.
        """
        broken = [entry for entry in self.lineage if entry not in known_versions]
        return {"model_id": self.model_id, "version": self.version,
                "lineage_ok": not broken, "broken_links": broken}


def tollgate_kpis(models, as_of_day):
    """Operationalisation KPIs across a set of model versions.

    - ``pct_passing_tollgates``: share of models whose every stage
      tollgate passes (0.0 when there are no models).
    - ``mean_time_to_compliance_days``: mean days from submission to
      the first all-pass day, over models that have one (None when
      no model has passed yet).
    - ``pass_rate_by_principle``: share of checkpoints passed per
      ethics principle, across all models.
    - ``pass_rate_by_stage``: share of checkpoints passed per
      lifecycle stage, across all models.
    """
    total = len(models)
    passing = sum(1 for m in models if m.fully_governed())
    compliant = [
        m.passed_day - m.submitted_day for m in models
        if m.passed_day is not None and m.fully_governed()
    ]
    mean_time = (
        round(sum(compliant) / len(compliant), 2) if compliant else None
    )

    def _rate(checkpoints):
        checked = sum(len(checkpoints) for _ in models)
        if checked == 0:
            return 0.0
        passed = 0
        for model in models:
            results = model.evaluate_checkpoints()
            passed += sum(1 for c in checkpoints if results[c.checkpoint_id])
        return round(passed / checked, 4)

    return {
        "models_tracked": total,
        "pct_passing_tollgates": round(passing / total, 4) if total else 0.0,
        "mean_time_to_compliance_days": mean_time,
        "pass_rate_by_principle": {
            p: _rate([c for c in CHECKPOINTS if c.principle == p])
            for p in PRINCIPLES
        },
        "pass_rate_by_stage": {
            s: _rate(CHECKPOINTS_BY_STAGE[s]) for s in LIFECYCLE_STAGES
        },
        "as_of_day": as_of_day,
    }
