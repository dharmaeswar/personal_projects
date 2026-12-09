"""Demo the agentic-AI triage assistant on a seeded failed run.

Builds one synthetic failed run (a stale extract plus a failed PublishGold
task, the two failures the triage agent can safely act on), runs
``triage_run``, prints the human summary, and writes the triage plus an
audit entry to ``ai_assist_report.json``.

Nothing here calls an LLM or executes a fix — the agent proposes, a
human disposes. The demo decision recorded in the audit entry is
"approved_retry", the decision a human on-call would record after
reviewing the recommendation.
"""

import json
import os

from claims_platform.ai_assist import audit_entry, summarize_for_human, triage_run

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    failed_run = {
        "logical_date": "2026-11-15",
        "failed_tasks": ["PublishGold"],
        "quality_failures": ["freshness_breach"],
        "sla_breaches": [],
        "quarantined": 24,
        "ml_flagged": 0,
    }
    triage = triage_run(failed_run)
    entry = audit_entry(triage, decided_by="on-call (demo)",
                        decision="approved_retry")
    print(summarize_for_human(triage))
    print(f"Safe automated action: {triage['safe_auto_action']}")
    print(f"Escalate: {triage['escalate']}")
    out = os.path.join(BASE, "ai_assist_report.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"triage": triage, "audit": entry}, fh, indent=2)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
