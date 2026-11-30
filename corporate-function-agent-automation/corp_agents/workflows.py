# Agent workflows that embed with corporate function teams.
#
# Each workflow maps how work gets done today (the steps a finance or HR
# teammate would do by hand), then automates the steps through the MCP
# tool server. Low-risk steps auto-approve; medium- and high-risk steps
# need an explicit human decision, and a missing or denied approval stops
# the workflow. Every step lands in the audit log, so any run can be
# replayed end to end.
from __future__ import annotations

import itertools

from .mcp_server import ToolServer
from .observability import TraceStore, timed_span
from .skills import SubagentRunner, expense_finding, get_skill
from .store import Store

_approval_counter = itertools.count(1)


class WorkflowResult:
    def __init__(self, workflow: str, status: str, steps: list[dict],
                 detail: str = ""):
        self.workflow = workflow
        self.status = status  # completed | needs_approval | blocked | failed
        self.steps = steps
        self.detail = detail

    def to_dict(self) -> dict:
        return {"workflow": self.workflow, "status": self.status,
                "steps": self.steps, "detail": self.detail}


class AgentWorkflow:
    def __init__(self, store: Store, tools: ToolServer,
                 traces: TraceStore | None = None):
        self.store = store
        self.tools = tools
        self.traces = traces or TraceStore()

    def _step(self, steps: list[dict], name: str, risk: str, outcome: str) -> None:
        steps.append({"step": name, "risk": risk, "outcome": outcome})

    def _request_approval(self, kind: str, ref: str, reason: str) -> str:
        approval_id = f"A{next(_approval_counter):04d}"
        self.store.approvals[approval_id] = {
            "id": approval_id, "kind": kind, "ref": ref,
            "reason": reason, "status": "pending",
        }
        self.store.record_audit("agent", "approval_requested",
                                f"{kind} {ref}: {reason}")
        return approval_id

    # -- finance: expense approval ------------------------------------
    def run_expense_approval(self, report_id: str) -> WorkflowResult:
        skill = get_skill("finance-expense-review")
        steps: list[dict] = []
        with timed_span(self.traces, "expense-approval", "workflow", tokens=450):
            try:
                expense = self.tools.call("finance.get_expense",
                                          {"report_id": report_id})
            except Exception as exc:  # unknown report
                self._step(steps, "fetch expense", "low", f"failed: {exc}")
                return WorkflowResult("expense-approval", "failed", steps, str(exc))
            self._step(steps, "fetch expense", "low",
                       f"fetched {report_id} (${expense['amount']:.2f})")
            if not skill.allows("finance.check_policy"):
                return WorkflowResult("expense-approval", "failed", steps,
                                      "skill does not allow policy check")
            policy = self.tools.call("finance.check_policy",
                                     {"report_id": report_id})
            if policy["violations"]:
                self._step(steps, "policy check", "medium",
                           "violations: " + "; ".join(policy["violations"]))
                approval_id = self._request_approval(
                    "expense", report_id, "; ".join(policy["violations"]))
                self.store.expense_status[report_id] = "needs_approval"
                return WorkflowResult(
                    "expense-approval", "needs_approval", steps,
                    f"routed to human approver as {approval_id}")
            self._step(steps, "policy check", "low", "compliant, no violations")
            if policy["needs_manager_approval"]:
                approval_id = self._request_approval(
                    "expense", report_id,
                    f"amount exceeds auto-approve limit for {policy['category']}")
                self.store.expense_status[report_id] = "needs_approval"
                return WorkflowResult("expense-approval", "needs_approval", steps,
                                      f"routed to manager as {approval_id}")
            self.store.expense_status[report_id] = "approved"
            self.store.record_audit("agent", "expense_approved",
                                    f"{report_id} auto-approved")
            self._step(steps, "auto-approve", "low", "approved within policy")
            return WorkflowResult("expense-approval", "completed", steps,
                                  f"{report_id} approved")

    def run_expense_review_batch(self, report_ids: list[str]) -> dict:
        """Review a batch of reports with one subagent per report."""
        runner = SubagentRunner(self.tools)
        with timed_span(self.traces, "expense-review-batch", "workflow",
                        tokens=200 * max(len(report_ids), 1)):
            result = runner.review(report_ids, expense_finding)
        result["workflow"] = "expense-review-batch"
        return result

    # -- HR: onboarding -----------------------------------------------
    def run_onboarding(self, employee_id: str) -> WorkflowResult:
        skill = get_skill("hr-onboarding")
        steps: list[dict] = []
        with timed_span(self.traces, "onboarding", "workflow", tokens=380):
            try:
                employee = self.tools.call("hr.get_employee",
                                           {"employee_id": employee_id})
                status = self.tools.call("hr.onboarding_status",
                                         {"employee_id": employee_id})
            except Exception as exc:
                self._step(steps, "fetch employee", "low", f"failed: {exc}")
                return WorkflowResult("onboarding", "failed", steps, str(exc))
            self._step(steps, "fetch employee", "low",
                       f"{employee['name']} ({employee['title']})")
            if status["complete"]:
                self._step(steps, "checklist", "low", "already complete")
                return WorkflowResult("onboarding", "completed", steps,
                                      "onboarding already complete")
            if not skill.allows("hr.onboarding_status"):
                return WorkflowResult("onboarding", "failed", steps,
                                      "skill does not allow status check")
            open_tasks = [t for t in status["tasks"] if not t["done"]]
            for task in open_tasks:
                # IT-owned provisioning is medium risk: needs a human to
                # confirm access was actually granted before marking done.
                if task["owner"] == "it":
                    self._step(steps, task["task"], "medium",
                               "routed to IT for confirmation")
                    self._request_approval("onboarding-task", employee_id,
                                           f"confirm: {task['task']}")
                    continue
                self.store.complete_onboarding_task(employee_id, task["task"])
                self._step(steps, task["task"], "low", "completed")
            remaining = [t for t in
                         self.store.onboarding_tasks(employee_id) if not t["done"]]
            if remaining:
                return WorkflowResult(
                    "onboarding", "needs_approval", steps,
                    f"{len(remaining)} task(s) waiting on IT confirmation")
            self.store.record_audit("agent", "onboarding_completed", employee_id)
            return WorkflowResult("onboarding", "completed", steps,
                                  f"onboarding complete for {employee_id}")
