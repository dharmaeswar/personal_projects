# MCP-style tool server: the reusable library other engineering teams
# build AI agents on top of. Tools declare a JSON input schema; every
# call is validated against that schema before dispatch, and every call
# is traced (latency, tokens, outcome) so agent behaviour is observable.
# This mirrors the Model Context Protocol shape: named tools, typed
# inputs, structured outputs, and a single call entry point.
from __future__ import annotations

from .observability import TraceStore, timed_span
from .store import DEPARTMENT_BUDGETS, POLICY, Store

# Token estimates are seeded stand-ins for model usage per tool call.
_TOOL_TOKENS = {
    "finance.get_expense": 120, "finance.check_policy": 180,
    "finance.budget_variance": 220, "finance.get_invoice": 120,
    "hr.get_employee": 100, "hr.onboarding_status": 140,
    "hr.pto_balance": 100, "admin.list_pending_approvals": 90,
}

# JSON-schema-style declarations: property -> expected Python type name.
_SCHEMAS: dict[str, dict[str, str]] = {
    "finance.get_expense": {"report_id": "str"},
    "finance.check_policy": {"report_id": "str"},
    "finance.budget_variance": {"dept": "str", "month": "str"},
    "finance.get_invoice": {"invoice_id": "str"},
    "hr.get_employee": {"employee_id": "str"},
    "hr.onboarding_status": {"employee_id": "str"},
    "hr.pto_balance": {"employee_id": "str"},
    "admin.list_pending_approvals": {},
}

_TYPE_MAP = {"str": str, "int": int, "float": (int, float), "bool": bool}


class ToolError(Exception):
    """Raised for unknown tools, bad arguments, or missing records."""


class ToolServer:
    def __init__(self, store: Store, traces: TraceStore | None = None):
        self.store = store
        self.traces = traces or TraceStore()
        self._handlers = {
            "finance.get_expense": self._get_expense,
            "finance.check_policy": self._check_policy,
            "finance.budget_variance": self._budget_variance,
            "finance.get_invoice": self._get_invoice,
            "hr.get_employee": self._get_employee,
            "hr.onboarding_status": self._onboarding_status,
            "hr.pto_balance": self._pto_balance,
            "admin.list_pending_approvals": self._pending_approvals,
        }

    def list_tools(self) -> list[dict]:
        return [{"name": name, "input_schema": dict(schema)}
                for name, schema in _SCHEMAS.items()]

    def call(self, name: str, args: dict | None = None) -> dict:
        args = dict(args or {})
        if name not in self._handlers:
            raise ToolError(f"unknown tool: {name}")
        self._validate(name, args)
        with timed_span(self.traces, name, "tool", tokens=_TOOL_TOKENS.get(name, 0)):
            return self._handlers[name](args)

    def _validate(self, name: str, args: dict) -> None:
        schema = _SCHEMAS[name]
        for key, type_name in schema.items():
            if key not in args:
                raise ToolError(f"{name}: missing required argument '{key}'")
            if not isinstance(args[key], _TYPE_MAP[type_name]):
                raise ToolError(
                    f"{name}: argument '{key}' must be {type_name}, "
                    f"got {type(args[key]).__name__}")
        extra = sorted(set(args) - set(schema))
        if extra:
            raise ToolError(f"{name}: unexpected arguments {extra}")

    # -- finance tools -------------------------------------------------
    def _get_expense(self, args: dict) -> dict:
        expense = self.store.expense(args["report_id"])
        if expense is None:
            raise ToolError(f"expense report not found: {args['report_id']}")
        return expense

    def _check_policy(self, args: dict) -> dict:
        expense = self.store.expense(args["report_id"])
        if expense is None:
            raise ToolError(f"expense report not found: {args['report_id']}")
        policy = POLICY[expense["category"]]
        violations: list[str] = []
        if policy["receipt_required"] and not expense["receipt"]:
            violations.append("receipt required but not attached")
        over_auto = expense["amount"] > policy["auto_approve_limit"]
        if over_auto:
            violations.append(
                f"amount ${expense['amount']:.2f} exceeds auto-approve "
                f"limit ${policy['auto_approve_limit']:.2f} for {expense['category']}")
        return {"report_id": expense["id"], "category": expense["category"],
                "amount": expense["amount"], "violations": violations,
                "needs_manager_approval": over_auto,
                "compliant": not violations}

    def _budget_variance(self, args: dict) -> dict:
        dept, month = args["dept"], args["month"]
        budget = DEPARTMENT_BUDGETS.get(dept, {}).get(month)
        if budget is None:
            raise ToolError(f"no budget for {dept} in {month}")
        spent = self.store.month_spend(dept, month)
        return {"dept": dept, "month": month, "budget": budget,
                "spent": round(spent, 2), "remaining": round(budget - spent, 2),
                "variance_pct": round((spent - budget) / budget * 100, 1)}

    def _get_invoice(self, args: dict) -> dict:
        invoice = self.store.invoice(args["invoice_id"])
        if invoice is None:
            raise ToolError(f"invoice not found: {args['invoice_id']}")
        return invoice

    # -- HR tools -------------------------------------------------------
    def _get_employee(self, args: dict) -> dict:
        employee = self.store.employee(args["employee_id"])
        if employee is None:
            raise ToolError(f"employee not found: {args['employee_id']}")
        return employee

    def _onboarding_status(self, args: dict) -> dict:
        tasks = self.store.onboarding_tasks(args["employee_id"])
        if tasks is None:
            raise ToolError(f"no onboarding plan for {args['employee_id']}")
        done = sum(1 for t in tasks if t["done"])
        return {"employee_id": args["employee_id"], "tasks": tasks,
                "done": done, "total": len(tasks),
                "complete": done == len(tasks)}

    def _pto_balance(self, args: dict) -> dict:
        employee = self.store.employee(args["employee_id"])
        if employee is None:
            raise ToolError(f"employee not found: {args['employee_id']}")
        return {"employee_id": employee["id"], "pto_days": employee["pto_days"]}

    # -- admin tools ----------------------------------------------------
    def _pending_approvals(self, args: dict) -> dict:
        pending = [a for a in self.store.approvals.values()
                   if a["status"] == "pending"]
        return {"pending": pending, "count": len(pending)}
