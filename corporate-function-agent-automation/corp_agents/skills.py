# AI coding-agent skills and subagents.
#
# A "skill" is a named pack of instructions plus the tools it may call —
# the same shape as the skills/subagents an AI coding agent (Copilot,
# Claude Code) loads for a task. A workflow runs under a skill, and a
# review step fans out to one subagent per item and merges the findings,
# so a blocking finding from any subagent fails the review.
from __future__ import annotations

from .mcp_server import ToolServer


class SkillPack:
    def __init__(self, name: str, instructions: str, allowed_tools: list[str]):
        self.name = name
        self.instructions = instructions
        self.allowed_tools = allowed_tools

    def allows(self, tool: str) -> bool:
        return tool in self.allowed_tools


SKILLS: dict[str, SkillPack] = {
    "finance-expense-review": SkillPack(
        "finance-expense-review",
        "Review an expense report against policy: fetch the report, run the "
        "policy check, and never approve a report with a violation yourself — "
        "route it to a human approver with the violation listed.",
        ["finance.get_expense", "finance.check_policy",
         "admin.list_pending_approvals"]),
    "finance-budget-watch": SkillPack(
        "finance-budget-watch",
        "Summarise a department's spend against budget for a month. Flag any "
        "department over 90% spent before the month ends.",
        ["finance.budget_variance", "finance.get_invoice"]),
    "hr-onboarding": SkillPack(
        "hr-onboarding",
        "Drive a new hire's onboarding checklist: check status, complete each "
        "open task through the owning team, and report what is still open. "
        "Never mark a task done that the owning team has not confirmed.",
        ["hr.get_employee", "hr.onboarding_status"]),
}


def get_skill(name: str) -> SkillPack:
    if name not in SKILLS:
        raise KeyError(f"unknown skill: {name}")
    return SKILLS[name]


class SubagentRunner:
    """Fan out one review subagent per item, then merge findings.

    Each subagent runs the same check function over its item through the
    tool server. A finding is a dict with ``severity`` ("info", "warning",
    "blocking") and ``message``. Any blocking finding fails the review.
    """

    def __init__(self, tools: ToolServer):
        self.tools = tools

    def review(self, items: list, check) -> dict:
        findings: list[dict] = []
        for item in items:
            result = check(self.tools, item)
            findings.extend(result)
        blocking = [f for f in findings if f["severity"] == "blocking"]
        return {"items_reviewed": len(items), "findings": findings,
                "blocking": len(blocking), "passed": not blocking}


def expense_finding(tools: ToolServer, report_id: str) -> list[dict]:
    """One review subagent's check for a single expense report."""
    policy = tools.call("finance.check_policy", {"report_id": report_id})
    findings = []
    for violation in policy["violations"]:
        findings.append({"severity": "blocking", "report_id": report_id,
                         "message": violation})
    if policy["compliant"]:
        findings.append({"severity": "info", "report_id": report_id,
                         "message": "compliant with policy"})
    return findings
