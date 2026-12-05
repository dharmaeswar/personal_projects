"""Demo: scope, plan, QA and launch one FDE pilot end to end.

Run: python run_demo.py
Uses a synthetic industrial customer (seeded, fictional) to show the full
Deployment Strategist flow: value case -> PRD -> sprint plan -> QA -> launch.
"""

import json

from fde_scoping.launch import Launch, QACheck
from fde_scoping.pilot import BacklogItem, Escalation, Pilot
from fde_scoping.prd import PRD, SuccessCriterion
from fde_scoping.value import ValueCase, ValueDriver

case = ValueCase(
    customer="Fictional Industrial Co.",
    current_annual_tco_usd=4_200_000,
    pilot_cost_usd=180_000,
    full_rollout_cost_usd=1_400_000,
)
case.add_driver(ValueDriver("analyst hours saved", 48_000, 95, confidence=0.8))
case.add_driver(ValueDriver("scrap reduced (units)", 120_000, 40, confidence=0.7))
case.add_driver(ValueDriver("unplanned downtime avoided (hours)", 900, 2_500, confidence=0.6))

prd = PRD(
    title="Predictive quality pilot — Fictional Industrial Co.",
    customer="Fictional Industrial Co.",
    problem_statement="Quality escapes cost the plant $4.2M a year in scrap and rework.",
    timeline_weeks=8,
)
prd.add_scope_item("Ingest sensor + MES data into a Databricks lakehouse")
prd.add_scope_item("Train a defect-risk model on 12 months of history")
prd.add_scope_item("Operator dashboard with daily defect-risk alerts")
prd.add_success_criterion(SuccessCriterion(
    "cut scrap rate", "scrap_rate_pct", 2.0, "percent", baseline=4.5))
prd.add_success_criterion(SuccessCriterion(
    "analyst hours saved per week", "hours_saved_per_week", 40, "hours"))

pilot = Pilot(name="Predictive quality pilot")
pilot.add_item(BacklogItem("Lakehouse ingest pipeline", 8, 1, "done"))
pilot.add_item(BacklogItem("Defect-risk model v1", 13, 2, "done"))
pilot.add_item(BacklogItem("Operator alert dashboard", 8, 3, "doing"))
pilot.add_item(BacklogItem("War-room runbook + training", 5, 4, "todo"))
pilot.raise_escalation(Escalation(
    "MES feed drops nightly at 02:00", "plant IT lead", "deployment strategist"))
pilot.resolve_escalation(0, "IT added a retry window; feed stable for 5 nights")

launch = Launch(pilot_name="Predictive quality pilot")
for desc in ("Model outputs match QA holdout within tolerance",
             "Dashboard loads in under 3 seconds for 50 operators",
             "Rollback plan tested end to end"):
    launch.add_qa_check(QACheck(desc, passed=True))
launch.add_runbook_step("Freeze model version and snapshot training data")
launch.add_runbook_step("Enable alerts for the night shift first, then all shifts")
launch.record_adoption("hours_saved_per_week", 40, 52)
launch.record_adoption("scrap_rate_pct", 2.0, 1.8, higher_is_better=False)

report = {
    "value_case": case.summary(),
    "prd_shippable": prd.is_shippable(),
    "pilot_progress_pct": pilot.progress_pct,
    "open_escalations": len(pilot.open_escalations),
    "launch_ready": launch.is_ready_to_launch(),
    "qa_pass_rate_pct": launch.qa_pass_rate,
    "adoption": launch.adoption_report(),
    "value_proven": launch.value_proven(),
}
print(json.dumps(report, indent=2))
