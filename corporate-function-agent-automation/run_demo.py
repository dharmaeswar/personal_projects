"""Demo: run one expense approval, one batch review and one onboarding
workflow, then print the admin views (approvals, traces, audit)."""
from corp_agents.mcp_server import ToolServer
from corp_agents.observability import TraceStore
from corp_agents.store import Store
from corp_agents.workflows import AgentWorkflow

if __name__ == "__main__":
    store = Store()
    traces = TraceStore()
    tools = ToolServer(store, traces)
    flow = AgentWorkflow(store, tools, traces)

    print("== expense X2001 (compliant, within limits) ==")
    print(flow.run_expense_approval("X2001").to_dict())
    print("== expense X2002 (missing receipt) ==")
    print(flow.run_expense_approval("X2002").to_dict())
    print("== batch review of X2001..X2004 ==")
    print(flow.run_expense_review_batch(["X2001", "X2002", "X2003", "X2004"]))
    print("== onboarding E1003 ==")
    print(flow.run_onboarding("E1003").to_dict())
    print("== pending approvals ==")
    print(tools.call("admin.list_pending_approvals", {}))
    print("== trace summary ==")
    print(traces.summary())
    print("== audit log ==")
    for entry in store.audit:
        print(entry)
