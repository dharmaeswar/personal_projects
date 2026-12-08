"""End-to-end AI governance demo.

Seeds four synthetic AI use cases, runs the risk assessment and
approval gate on each, and writes ``ai_governance_report.txt`` and
``ai_governance_report.json`` next to this file.

All data is synthetic and seeded in this file. Nothing here touches a
real governance system — the registry, scoring and gate all run in
memory as a local simulation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance.ai_governance import AIUseCase, assess_all  # noqa: E402

USE_CASES = [
    AIUseCase(
        use_case_id="UC-101",
        name="Customer support reply drafting (generative)",
        owner="customer-experience",
        domain="support",
        model_type="generative",
        datasets=["support_tickets"],
        personal_data=True,
        automated_decision=False,
        external_facing=True,
        human_review=True,
        implemented_controls=["GOV-01", "MAP-01", "MAP-02", "MEA-02", "MAN-01"],
    ),
    AIUseCase(
        use_case_id="UC-102",
        name="Billing anomaly detection (predictive)",
        owner="revenue-operations",
        domain="billing",
        model_type="predictive",
        datasets=["transactions"],
        personal_data=True,
        automated_decision=True,
        external_facing=False,
        human_review=True,
        implemented_controls=[
            "GOV-01", "GOV-02", "MAP-01", "MAP-02", "MEA-01", "MEA-02", "MAN-01", "MAN-02",
        ],
    ),
    AIUseCase(
        use_case_id="UC-103",
        name="Outage triage classifier (predictive, no customer impact)",
        owner="grid-operations",
        domain="operations",
        model_type="predictive",
        datasets=["support_tickets"],
        personal_data=False,
        automated_decision=False,
        external_facing=False,
        human_review=True,
        implemented_controls=[],
    ),
    AIUseCase(
        use_case_id="UC-104",
        name="Credit-limit decisions without human review (predictive)",
        owner="credit-risk",
        domain="lending",
        model_type="predictive",
        datasets=["loan_applications"],
        personal_data=True,
        automated_decision=True,
        external_facing=True,
        human_review=False,
        implemented_controls=["GOV-01"],
    ),
]


def main() -> int:
    assessments = assess_all(USE_CASES)
    lines = ["AI Governance Assessment Report", "=" * 32, ""]
    for a in assessments:
        lines.append(f"{a.use_case_id} — {a.name}")
        lines.append(
            f"  Tier: {a.tier} | Verdict: {a.verdict} | "
            f"Required controls: {len(a.required)} | Missing: {len(a.missing)}"
        )
        lines.append(
            "  Scores: "
            + ", ".join(f"{d}={s}" for d, s in a.scores.items())
        )
        for finding in a.findings:
            lines.append(f"  - {finding}")
        lines.append("")
    report = "\n".join(lines)
    print(report)
    here = Path(__file__).resolve().parent
    (here / "ai_governance_report.txt").write_text(report, encoding="utf-8")
    (here / "ai_governance_report.json").write_text(
        json.dumps([a.to_dict() for a in assessments], indent=2),
        encoding="utf-8",
    )
    blocked = sum(1 for a in assessments if a.verdict == "BLOCKED")
    print(f"Assessed {len(assessments)} use cases: {blocked} blocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
