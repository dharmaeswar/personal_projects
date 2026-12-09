"""Agentic-AI-assisted triage for pipeline runs.

Mirrors the Northwestern Mutual Software Engineer II JD line: "Explores and
implements AI and agentic AI capabilities in data engineering workflows,
with appropriate oversight and controls."

What this is: a deterministic triage agent that reads one pipeline run's
signals — failed DAG tasks, data-quality check failures, SLA breaches,
quarantine counts, ML review-queue size — and drafts a structured triage
recommendation: the most likely cause, the evidence for it, the suggested
fix, and whether any safe automated action applies.

What it is NOT: it does not call an LLM, it does not execute fixes, and
it never auto-remediates anything destructive. The agent proposes; a
human disposes. The only automated action it may ever recommend is a
single retry of a failed task or a single re-run of a stale extract —
the same narrow, safe automation `data_platform_operations` already
encodes — and every recommendation carries `requires_human_approval`
for anything beyond that. Every triage writes an audit entry so the
decision, its evidence, and who approved it are traceable.

The mapping to a real agentic workflow is one-to-one: the run summary is
the agent's tool output, `triage_run` is the agent's reasoning step,
`safe_auto_action` is the tool call the agent is allowed to make, and
the audit entry is the agent's trace. Swapping the rule engine for an
LLM-backed agent changes the reasoning, not the guardrails.
"""

# Failure signatures the agent recognises, in priority order. Each maps a
# signal to a cause, a fix, and the only safe automated action (if any).
SIGNATURES = (
    {
        "key": "schema_drift",
        "signal": "schema_drift",
        "cause": "Source schema changed (missing/renamed column or dtype drift).",
        "fix": "Compare the new source schema with the silver schema, update "
               "the mapping, and re-run the silver validation before publishing.",
        "auto_action": None,
    },
    {
        "key": "duplicate_key",
        "signal": "duplicate_key",
        "cause": "Duplicate keys arrived in the extract (re-sent source file or "
                 "overlapping window).",
        "fix": "Re-run the dedup window rule (latest ingested_at wins) and "
               "confirm the duplicate count matches the re-send.",
        "auto_action": None,
    },
    {
        "key": "freshness_breach",
        "signal": "freshness_breach",
        "cause": "Source extract is stale — the upstream feed did not land on time.",
        "fix": "Re-run the extract once; if it is still stale, escalate to the "
               "source owner instead of retrying in a loop.",
        "auto_action": "rerun_extract_once",
    },
    {
        "key": "row_count_drop",
        "signal": "row_count_drop",
        "cause": "Row count fell well below the expected band — partial extract "
                 "or an upstream filter changed.",
        "fix": "Check the source row count and the extract window before "
               "re-running; do not publish a partial gold table.",
        "auto_action": None,
    },
    {
        "key": "task_failure",
        "signal": "task_failure",
        "cause": "A DAG task failed (transient error or a bug in the step).",
        "fix": "Read the task error, fix the cause, then retry the task once; "
               "a second failure stops automation and goes to a human.",
        "auto_action": "retry_task_once",
    },
    {
        "key": "sla_breach",
        "signal": "sla_breach",
        "cause": "A task ran past its SLA budget — cost or performance regression.",
        "fix": "Check the task duration trend and the DBU cost for the run; "
               "consider partition pruning or a smaller cluster before the "
               "next scheduled run.",
        "auto_action": None,
    },
    {
        "key": "ml_flag_spike",
        "signal": "ml_flag_spike",
        "cause": "The ML review queue spiked — paid amounts look unusual for "
                 "their billed amounts and cohorts.",
        "fix": "Send the flagged claims to the human review queue; the model "
               "never auto-denies or auto-pays.",
        "auto_action": None,
    },
)

# Safe automated actions the agent may ever recommend. Anything else
# (schema changes, deletes, re-publishes, config edits) is never automated.
SAFE_AUTO_ACTIONS = ("retry_task_once", "rerun_extract_once")


def triage_run(run):
    """Triage one pipeline run and return a structured recommendation.

    ``run`` is a plain dict of run signals, e.g.::

        {
            "logical_date": "2026-11-15",
            "failed_tasks": ["PublishGold"],
            "quality_failures": ["freshness_breach"],
            "sla_breaches": [],
            "quarantined": 0,
            "ml_flagged": 0,
        }

    Returns a dict with ``status`` ("healthy" or "needs_attention"),
    ``findings`` (one per recognised signal, in priority order),
    ``safe_auto_action`` (at most one, the first safe action found, or
    None), ``escalate`` (True when no signature matches or a finding has
    no safe action), and ``requires_human_approval`` (True whenever the
    run needs attention — the agent proposes, a human disposes).
    """
    signals = []
    for task in run.get("failed_tasks") or []:
        signals.append(("task_failure", f"task {task!r} failed"))
    for failure in run.get("quality_failures") or []:
        signals.append((failure, f"quality check failed: {failure}"))
    for breach in run.get("sla_breaches") or []:
        signals.append(("sla_breach", f"task {breach!r} exceeded its SLA"))
    if (run.get("ml_flagged") or 0) >= 5:
        signals.append(("ml_flag_spike",
                        f"{run['ml_flagged']} claims flagged for human review"))
    if (run.get("quarantined") or 0) >= 25:
        signals.append(("row_count_drop",
                        f"{run['quarantined']} rows quarantined, above the "
                        "expected defect band"))

    findings = []
    for key, evidence in signals:
        signature = next((s for s in SIGNATURES if s["key"] == key), None)
        if signature is None:
            findings.append({
                "signal": key,
                "evidence": evidence,
                "cause": "Unrecognised failure signal.",
                "fix": "Escalate to the on-call engineer; do not improvise a fix.",
                "auto_action": None,
            })
        else:
            findings.append({
                "signal": key,
                "evidence": evidence,
                "cause": signature["cause"],
                "fix": signature["fix"],
                "auto_action": signature["auto_action"],
            })

    safe_actions = [f["auto_action"] for f in findings
                    if f["auto_action"] in SAFE_AUTO_ACTIONS]
    escalate = bool(findings) and (
        any(f["auto_action"] is None for f in findings)
        or any(f["signal"] not in {s["key"] for s in SIGNATURES}
               for f in findings))
    return {
        "logical_date": run.get("logical_date"),
        "status": "healthy" if not findings else "needs_attention",
        "findings": findings,
        "safe_auto_action": safe_actions[0] if safe_actions else None,
        "escalate": escalate,
        "requires_human_approval": bool(findings),
    }


def audit_entry(triage, decided_by, decision):
    """One traceable audit entry for a triage decision.

    ``decision`` is what the human decided ("approved_retry",
    "approved_rerun", "escalated", "dismissed"). The entry records the
    run date, every finding's signal and cause, the safe action proposed,
    and who decided — so an agentic action is never untraceable.
    """
    return {
        "logical_date": triage.get("logical_date"),
        "status": triage["status"],
        "signals": [f["signal"] for f in triage["findings"]],
        "causes": [f["cause"] for f in triage["findings"]],
        "safe_auto_action_proposed": triage["safe_auto_action"],
        "decided_by": decided_by,
        "decision": decision,
        "requires_human_approval": triage["requires_human_approval"],
    }


def summarize_for_human(triage):
    """One plain-language paragraph for the on-call engineer."""
    if triage["status"] == "healthy":
        return (f"Run {triage.get('logical_date')}: healthy — no failed tasks, "
                "no quality failures, no SLA breaches. Nothing to do.")
    lines = [f"Run {triage.get('logical_date')} needs attention:"]
    for finding in triage["findings"]:
        lines.append(f"- {finding['evidence']}: {finding['cause']}")
    if triage["safe_auto_action"]:
        lines.append(f"Safe automated action: {triage['safe_auto_action']} "
                     "(once only, then stop).")
    if triage["escalate"]:
        lines.append("Escalate to the on-call engineer — a human decides.")
    return "\n".join(lines)
