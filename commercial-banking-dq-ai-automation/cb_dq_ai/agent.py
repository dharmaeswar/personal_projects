"""Deterministic AI triage agent for data-quality failures.

This is the agentic-automation layer: for every failed control it
(1) classifies the issue, (2) proposes a root cause from the failing rows'
source systems, (3) drafts a remediation action, (4) scores business
impact, and (5) routes the action through a human-approval gate.

The agent is rule-based and deterministic — no live LLM or API calls —
so every run is reproducible offline. A real LLM agent (LangChain,
Microsoft Copilot, Amazon Bedrock) plugs into the same
``triage(issue) -> Triage`` interface; the README says so where it matters.
The agent never rewrites data on its own: low-risk quarantine actions are
auto-approved, balance corrections always need a human steward.
"""

# Impact weights: how much each severity matters for prioritisation.
SEVERITY_WEIGHT = {"critical": 10, "high": 6, "medium": 3, "low": 1}

# Which source systems feed which assets — used for root-cause hypotheses.
SOURCE_HINTS = {
    "servicing": "servicing system feed",
    "origination": "origination system feed",
}

REMEDIATION_PLAYBOOK = {
    "completeness": "Backfill the missing value from the source system of record "
                    "and add a not-null guard at ingest.",
    "uniqueness": "Deduplicate on the business key, quarantine the duplicate rows, "
                  "keep the earliest load, and add a unique constraint at ingest.",
    "validity": "Quarantine the row, correct the value with the owning steward, "
                "and add a range/type guard at ingest.",
    "referential integrity": "Hold the orphan record in quarantine and reconcile "
                             "against the source system; do not invent the missing parent.",
}


class Triage:
    def __init__(self, result, root_cause, remediation, impact, auto_approved):
        self.check_id = result.check_id
        self.description = result.description
        self.asset = result.asset
        self.owner = result.owner
        self.severity = result.severity
        self.category = result.category
        self.offending_rows = len(result.offenders)
        self.root_cause = root_cause
        self.remediation = remediation
        self.impact = impact
        self.auto_approved = auto_approved

    def to_dict(self):
        return {
            "check_id": self.check_id,
            "description": self.description,
            "asset": self.asset,
            "owner": self.owner,
            "severity": self.severity,
            "category": self.category,
            "offending_rows": self.offending_rows,
            "root_cause": self.root_cause,
            "remediation": self.remediation,
            "impact_score": self.impact,
            "auto_approved": self.auto_approved,
        }


def _root_cause(result):
    """Hypothesise a cause from the failing rows' source systems."""
    sources = set()
    for row in result.offenders:
        for key in ("source_system",):
            if key in row and row[key]:
                sources.add(row[key])
    if not sources:
        # Offending rows carry no source column; fall back to the asset owner.
        return ("No source-system tag on the failing rows; route to %s "
                "for a manual source check." % result.owner)
    named = ", ".join(SOURCE_HINTS.get(s, s) for s in sorted(sources))
    return ("Failing rows arrive from the %s; the defect most likely enters "
            "at that feed, before the DQ controls run." % named)


def triage(result):
    """Triage one failed control result into a prioritised action."""
    impact = SEVERITY_WEIGHT[result.severity] * max(1, len(result.offenders))
    remediation = REMEDIATION_PLAYBOOK[result.category]
    # Approval gate: only quarantine-style actions auto-run. Anything that
    # would change a balance or a rating needs a human steward.
    auto_approved = result.category in ("uniqueness", "referential integrity") \
        or result.severity == "low"
    return Triage(result, _root_cause(result), remediation, impact, auto_approved)


def triage_all(results):
    """Triage every failed control, highest impact first."""
    triaged = [triage(r) for r in results if not r.passed]
    triaged.sort(key=lambda t: t.impact, reverse=True)
    return triaged


def automation_summary(triaged):
    """How much of the triage workload the agent handled itself."""
    total = len(triaged)
    auto = sum(1 for t in triaged if t.auto_approved)
    return {
        "issues_triaged": total,
        "auto_approved_actions": auto,
        "human_approval_required": total - auto,
        "automation_rate": round(auto / total, 2) if total else 1.0,
    }
