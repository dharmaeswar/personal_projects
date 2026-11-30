# Seeded synthetic data for corporate-function workflows.
# Every record is invented. No real employee, expense, invoice or
# company data is used. Deterministic: the same seed always yields
# the same store, so tests and demos are reproducible offline.
from __future__ import annotations

import copy

# Expense policy: per-category receipt requirement and approval limits.
POLICY = {
    "travel": {"receipt_required": True, "auto_approve_limit": 500.0},
    "meals": {"receipt_required": True, "auto_approve_limit": 150.0},
    "software": {"receipt_required": True, "auto_approve_limit": 1000.0},
    "office": {"receipt_required": False, "auto_approve_limit": 250.0},
}

DEPARTMENT_BUDGETS = {
    # department -> {month: budget}
    "finance": {"2026-11": 42000.0},
    "hr": {"2026-11": 18000.0},
    "engineering": {"2026-11": 95000.0},
}


def _seed() -> dict:
    return {
        "employees": {
            "E1001": {"id": "E1001", "name": "Asha Rao", "dept": "finance",
                      "title": "Finance Analyst", "manager": "E1004",
                      "pto_days": 12, "start_date": "2024-03-04",
                      "onboarding_done": True},
            "E1002": {"id": "E1002", "name": "Ben Ortiz", "dept": "hr",
                      "title": "HR Generalist", "manager": "E1005",
                      "pto_days": 8, "start_date": "2025-01-13",
                      "onboarding_done": True},
            "E1003": {"id": "E1003", "name": "Cara Lin", "dept": "engineering",
                      "title": "Software Engineer II", "manager": "E1006",
                      "pto_days": 15, "start_date": "2026-11-24",
                      "onboarding_done": False},
            "E1004": {"id": "E1004", "name": "Dev Patel", "dept": "finance",
                      "title": "Finance Manager", "manager": "E1007",
                      "pto_days": 20, "start_date": "2022-06-01",
                      "onboarding_done": True},
            "E1005": {"id": "E1005", "name": "Erin Walsh", "dept": "hr",
                      "title": "HR Manager", "manager": "E1007",
                      "pto_days": 18, "start_date": "2021-09-15",
                      "onboarding_done": True},
        },
        "expenses": {
            "X2001": {"id": "X2001", "employee": "E1001", "dept": "finance",
                      "category": "travel", "amount": 420.0, "month": "2026-11",
                      "receipt": True, "description": "Client site visit, airfare"},
            "X2002": {"id": "X2002", "employee": "E1002", "dept": "hr",
                      "category": "meals", "amount": 210.0, "month": "2026-11",
                      "receipt": False, "description": "Team lunch, no receipt attached"},
            "X2003": {"id": "X2003", "employee": "E1003", "dept": "engineering",
                      "category": "software", "amount": 1450.0, "month": "2026-11",
                      "receipt": True, "description": "Annual IDE licence renewal"},
            "X2004": {"id": "X2004", "employee": "E1001", "dept": "finance",
                      "category": "office", "amount": 180.0, "month": "2026-11",
                      "receipt": False, "description": "Printer paper and toner"},
        },
        "invoices": {
            "INV3001": {"id": "INV3001", "vendor": "Northwind Supplies",
                        "dept": "finance", "amount": 8200.0, "month": "2026-11",
                        "status": "unpaid", "due": "2026-12-05"},
            "INV3002": {"id": "INV3002", "vendor": "CloudHost Inc",
                        "dept": "engineering", "amount": 12400.0, "month": "2026-11",
                        "status": "paid", "due": "2026-11-20"},
        },
        "onboarding": {
            "E1003": [
                {"task": "Payroll setup", "done": False, "owner": "hr"},
                {"task": "Laptop provisioning", "done": False, "owner": "it"},
                {"task": "Systems access (email, chat, repo)", "done": False, "owner": "it"},
                {"task": "Compliance training", "done": False, "owner": "hr"},
                {"task": "Buddy intro and team welcome", "done": False, "owner": "manager"},
            ],
        },
    }


class Store:
    """In-memory store over the seeded data. Fresh copy per instance."""

    def __init__(self) -> None:
        self.data = _seed()
        # Mutable workflow state lives here, separate from the seed.
        self.expense_status: dict[str, str] = {}
        self.approvals: dict[str, dict] = {}
        self.audit: list[dict] = []

    def employee(self, employee_id: str) -> dict | None:
        return copy.deepcopy(self.data["employees"].get(employee_id))

    def expense(self, report_id: str) -> dict | None:
        return copy.deepcopy(self.data["expenses"].get(report_id))

    def invoice(self, invoice_id: str) -> dict | None:
        return copy.deepcopy(self.data["invoices"].get(invoice_id))

    def onboarding_tasks(self, employee_id: str) -> list[dict] | None:
        tasks = self.data["onboarding"].get(employee_id)
        return copy.deepcopy(tasks) if tasks is not None else None

    def complete_onboarding_task(self, employee_id: str, task_name: str) -> bool:
        tasks = self.data["onboarding"].get(employee_id)
        if tasks is None:
            return False
        for task in tasks:
            if task["task"] == task_name and not task["done"]:
                task["done"] = True
                return True
        return False

    def month_spend(self, dept: str, month: str) -> float:
        total = 0.0
        for exp in self.data["expenses"].values():
            if exp["dept"] == dept and exp["month"] == month:
                total += exp["amount"]
        for inv in self.data["invoices"].values():
            if inv["dept"] == dept and inv["month"] == month and inv["status"] == "paid":
                total += inv["amount"]
        return total

    def record_audit(self, actor: str, action: str, detail: str) -> None:
        self.audit.append({"actor": actor, "action": action, "detail": detail})
