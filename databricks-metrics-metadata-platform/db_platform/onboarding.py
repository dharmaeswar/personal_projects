"""Golden-path onboarding: the checklist that gets a team onto the platform
safely, and the starter pipeline scaffold it hands them.

Mirrors the Databricks platform team's golden paths: a new team gets the
same ordered steps every time — workspace access, catalog grants, a
cluster policy that fits, a first pipeline from a template, and its first
metric registered — and the platform can score how far along a team is
instead of guessing.
"""

from __future__ import annotations


GOLDEN_PATH_STEPS = [
    "workspace_access",
    "catalog_grants",
    "cluster_policy",
    "first_pipeline",
    "first_metric",
]

STEP_DESCRIPTIONS = {
    "workspace_access": "Team added to the Databricks workspace with SSO group.",
    "catalog_grants": "Unity Catalog grants on the team's catalog and schema.",
    "cluster_policy": "Cluster policy assigned; no ungoverned compute allowed.",
    "first_pipeline": "First pipeline deployed from the approved template.",
    "first_metric": "First metric registered in the metrics registry.",
}


class GoldenPath:
    """Tracks one team's progress along the golden path."""

    def __init__(self, team):
        self.team = team
        self.done = set()

    def complete(self, step):
        if step not in GOLDEN_PATH_STEPS:
            raise ValueError("unknown golden-path step %r" % step)
        self.done.add(step)

    def readiness(self):
        """Fraction of steps done, 0.0 to 1.0."""
        return round(len(self.done) / len(GOLDEN_PATH_STEPS), 2)

    def next_step(self):
        """First step not yet done, or None when the team is fully onboarded."""
        for step in GOLDEN_PATH_STEPS:
            if step not in self.done:
                return step
        return None

    def missing(self):
        return [s for s in GOLDEN_PATH_STEPS if s not in self.done]

    def report(self):
        return {
            "team": self.team,
            "readiness": self.readiness(),
            "done": [s for s in GOLDEN_PATH_STEPS if s in self.done],
            "missing": self.missing(),
            "next_step": self.next_step(),
        }


def starter_pipeline(team, source_table, target_table):
    """The scaffold a newly onboarded team starts from: an Airflow-style
    DAG definition (tasks, dependencies, retries) plus the bronze/silver
    table names. It is a definition, not a running Airflow deployment."""
    slug = team.lower().replace(" ", "_")
    return {
        "dag_id": "golden_path_%s" % slug,
        "team": team,
        "tasks": [
            {"task_id": "ingest", "depends_on": [], "retries": 2},
            {"task_id": "validate", "depends_on": ["ingest"], "retries": 1},
            {"task_id": "silver", "depends_on": ["validate"], "retries": 1},
            {"task_id": "publish_metrics", "depends_on": ["silver"], "retries": 1},
        ],
        "source_table": source_table,
        "target_table": target_table,
        "schedule": "daily",
    }
