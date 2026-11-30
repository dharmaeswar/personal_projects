# FastAPI service: the full-stack surface for the agent platform.
# REST endpoints expose the workflows and the MCP tool server, and the
# /admin endpoints are the data behind the admin screens: pending
# approvals, audit log, and agent observability. A thin web UI could be
# built on these endpoints; the API contract is the deliverable here.
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .mcp_server import ToolError, ToolServer
from .observability import TraceStore
from .store import Store
from .workflows import AgentWorkflow


def create_app(store: Store | None = None) -> FastAPI:
    store = store or Store()
    traces = TraceStore()
    tools = ToolServer(store, traces)
    workflow = AgentWorkflow(store, tools, traces)

    app = FastAPI(title="Corporate Function Agent Automation",
                  version="1.0.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "corporate-function-agent-automation"}

    @app.get("/tools")
    def list_tools() -> dict:
        return {"tools": tools.list_tools()}

    @app.post("/tools/{name}")
    def call_tool(name: str, body: ToolCall) -> dict:
        try:
            return tools.call(name, body.args)
        except ToolError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/workflows")
    def list_workflows() -> dict:
        return {"workflows": [
            {"name": "expense-approval",
             "description": "Review an expense report against policy; auto-approve "
                            "within limits, route violations to a human approver."},
            {"name": "expense-review-batch",
             "description": "Review many expense reports with one subagent per report."},
            {"name": "onboarding",
             "description": "Drive a new hire's onboarding checklist; IT-owned tasks "
                            "wait on human confirmation."},
        ]}

    @app.post("/workflows/expense-approval/run")
    def run_expense(body: ExpenseRun) -> dict:
        return workflow.run_expense_approval(body.report_id).to_dict()

    @app.post("/workflows/expense-review-batch/run")
    def run_batch(body: BatchRun) -> dict:
        if not body.report_ids:
            raise HTTPException(status_code=400, detail="report_ids must not be empty")
        return workflow.run_expense_review_batch(body.report_ids)

    @app.post("/workflows/onboarding/run")
    def run_onboarding(body: OnboardingRun) -> dict:
        return workflow.run_onboarding(body.employee_id).to_dict()

    @app.get("/admin/approvals")
    def pending_approvals() -> dict:
        return tools.call("admin.list_pending_approvals", {})

    @app.post("/admin/approvals/{approval_id}/decision")
    def decide_approval(approval_id: str, body: Decision) -> dict:
        if body.decision not in ("approved", "rejected"):
            raise HTTPException(status_code=400,
                                detail="decision must be approved or rejected")
        approval = store.approvals.get(approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="approval not found")
        if approval["status"] != "pending":
            raise HTTPException(status_code=400,
                                detail=f"approval already {approval['status']}")
        approval["status"] = body.decision
        if approval["kind"] == "expense" and body.decision == "approved":
            store.expense_status[approval["ref"]] = "approved"
        store.record_audit("human", f"approval_{body.decision}",
                           f"{approval_id} ({approval['kind']} {approval['ref']})")
        return approval

    @app.get("/admin/traces")
    def trace_summary() -> dict:
        return {"summary": traces.summary(), "spans": traces.spans}

    @app.get("/admin/audit")
    def audit_log() -> dict:
        return {"audit": store.audit}

    return app


class ToolCall(BaseModel):
    args: dict = {}


class ExpenseRun(BaseModel):
    report_id: str


class BatchRun(BaseModel):
    report_ids: list[str]


class OnboardingRun(BaseModel):
    employee_id: str


class Decision(BaseModel):
    decision: str  # approved | rejected


app = create_app()
