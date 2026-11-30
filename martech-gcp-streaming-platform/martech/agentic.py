"""Agentic services and Airflow-style orchestration, done defensibly.

The JD asks for agentic services end to end on top of the data and
pipelines — data access, orchestration, guardrails, evaluation,
deployment, monitoring — using Gemini, Claude, and other LLM platforms.
No live LLM is called here: the draft is templated from structured
facts, a deterministic evaluator scores it against ground truth, and a
human gate must approve it before anything touches a live campaign.
That is the same guardrail pattern as the campaign platform's AI assist.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- agentic


def draft_insight(facts: dict) -> str:
    """Draft a short insight summary from structured facts only.

    facts: {top_campaign, top_channel, conversions, revenue, quarantined}.
    The template stands in for the LLM call with the identical input
    contract; the evaluator and human gate below are the real controls.
    """
    return (
        f"Top campaign {facts['top_campaign']} on {facts['top_channel']} drove "
        f"{facts['conversions']} conversions and ${facts['revenue']:,.2f} revenue. "
        f"{facts['quarantined']} events were quarantined by data-quality checks."
    )


def evaluate_draft(draft: str, facts: dict) -> dict:
    """Deterministic evaluator: the draft must name the true top campaign
    and the true conversion count. Returns a 0.0–1.0 score."""
    checks = {
        "names_top_campaign": facts["top_campaign"] in draft,
        "names_conversion_count": str(facts["conversions"]) in draft,
        "names_quarantine_count": str(facts["quarantined"]) in draft,
    }
    score = sum(checks.values()) / len(checks)
    return {"score": round(score, 2), "checks": checks}


def human_gate(evaluation: dict, approved: bool) -> str:
    """Human review gate: a draft ships only on explicit approval AND a
    clean evaluation. Anything else is HELD."""
    if approved and evaluation["score"] >= 1.0:
        return "APPROVED"
    return "HELD"


def guardrail_check(draft: str, facts: dict) -> list[str]:
    """Guardrails on the draft before it can be shown: no invented numbers
    (every dollar figure must appear in the facts) and no PII (no user id)."""
    violations = []
    for amount in re.findall(r"\$([\d,]+\.\d{2})", draft):
        if float(amount.replace(",", "")) != round(facts["revenue"], 2):
            violations.append(f"unverified_amount:${amount}")
    if re.search(r"user-\d+", draft):
        violations.append("contains_user_id")
    return violations


# ------------------------------------------------------------ orchestration


class Task:
    def __init__(self, name: str, fn, retries: int = 1):
        self.name = name
        self.fn = fn
        self.retries = retries


class Dag:
    """Airflow-style DAG: tasks run in order, one retry per failed task,
    downstream tasks skipped on failure, every attempt recorded."""

    def __init__(self, name: str, tasks: list[Task]):
        self.name = name
        self.tasks = tasks
        self.attempts: list[dict] = []

    def run(self, context: dict) -> dict:
        for task in self.tasks:
            attempt = 0
            while True:
                attempt += 1
                try:
                    task.fn(context)
                    self.attempts.append(
                        {"task": task.name, "attempt": attempt, "status": "success"})
                    break
                except Exception as exc:  # noqa: BLE001 - record and retry/skip
                    self.attempts.append({"task": task.name, "attempt": attempt,
                                         "status": "failed", "error": str(exc)})
                    if attempt <= task.retries:
                        continue
                    return {"status": "failed", "failed_task": task.name,
                            "attempts": self.attempts}
        return {"status": "success", "attempts": self.attempts}
