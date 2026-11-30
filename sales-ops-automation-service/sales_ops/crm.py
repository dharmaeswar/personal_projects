"""In-memory CRM store for the sales-operations automation service.

This is a local stand-in for the record store on a CRM platform: accounts,
opportunities, quotes and workflow tasks, with the same shape of data a
sales-operations team works with. It is plain Python, not a real CRM, and
the query helper below models SOQL-style field selection (pick fields,
filter rows) in local code — it is not a claim of Salesforce experience.
All data is synthetic.
"""
from __future__ import annotations

from decimal import Decimal

from .models import Account, Opportunity, Quote, QuoteLine, WorkflowTask


class CrmStore:
    """A small in-memory store with sequential ids and duplicate guards."""

    def __init__(self):
        self.accounts: dict[str, Account] = {}
        self.opportunities: dict[str, Opportunity] = {}
        self.quotes: dict[str, Quote] = {}
        self.tasks: dict[str, WorkflowTask] = {}
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq:04d}"

    # -- accounts ------------------------------------------------------
    def create_account(self, *, name, industry, state, segment, owner_email) -> Account:
        if any(a.name.lower() == name.strip().lower() for a in self.accounts.values()):
            raise ValueError(f"an account named {name!r} already exists")
        account = Account(
            id=self._next_id("ACC"),
            name=name,
            industry=industry,
            state=state,
            segment=segment,
            owner_email=owner_email,
        )
        self.accounts[account.id] = account
        return account

    def get_account(self, account_id: str) -> Account:
        try:
            return self.accounts[account_id]
        except KeyError:
            raise KeyError(f"no account {account_id!r}")

    # -- opportunities -------------------------------------------------
    def create_opportunity(self, *, account_id, name, stage, amount, close_date,
                           owner_email) -> Opportunity:
        self.get_account(account_id)  # an opportunity needs a real account
        opp = Opportunity(
            id=self._next_id("OPP"),
            account_id=account_id,
            name=name,
            stage=stage,
            amount=amount,
            close_date=close_date,
            owner_email=owner_email,
        )
        self.opportunities[opp.id] = opp
        return opp

    def get_opportunity(self, opportunity_id: str) -> Opportunity:
        try:
            return self.opportunities[opportunity_id]
        except KeyError:
            raise KeyError(f"no opportunity {opportunity_id!r}")

    def query_opportunities(self, *, stage=None, min_amount=None, account_id=None,
                            fields=None) -> list:
        """SOQL-style query in local code: pick fields, filter rows.

        ``fields`` names the columns to return (default: every field).
        Unknown fields raise ValueError instead of silently dropping.
        """
        rows = list(self.opportunities.values())
        if stage is not None:
            rows = [o for o in rows if o.stage == stage]
        if account_id is not None:
            rows = [o for o in rows if o.account_id == account_id]
        if min_amount is not None:
            rows = [o for o in rows if o.amount >= Decimal(str(min_amount))]
        all_fields = ("id", "account_id", "name", "stage", "amount",
                      "close_date", "owner_email")
        if fields is None:
            fields = all_fields
        for f in fields:
            if f not in all_fields:
                raise ValueError(f"unknown opportunity field: {f!r}")
        return [{f: getattr(o, f) for f in fields} for o in rows]

    # -- quotes --------------------------------------------------------
    def create_quote(self, *, opportunity_id, lines) -> Quote:
        self.get_opportunity(opportunity_id)
        quote_lines = [QuoteLine(**line) for line in lines]
        quote = Quote(id=self._next_id("QTE"), opportunity_id=opportunity_id,
                      lines=quote_lines)
        self.quotes[quote.id] = quote
        return quote

    def get_quote(self, quote_id: str) -> Quote:
        try:
            return self.quotes[quote_id]
        except KeyError:
            raise KeyError(f"no quote {quote_id!r}")

    # -- workflow tasks ------------------------------------------------
    def create_task(self, *, opportunity_id, kind, title, assignee_email="") -> WorkflowTask:
        self.get_opportunity(opportunity_id)
        task = WorkflowTask(id=self._next_id("TSK"), opportunity_id=opportunity_id,
                            kind=kind, title=title, assignee_email=assignee_email)
        self.tasks[task.id] = task
        return task

    def tasks_for(self, opportunity_id: str) -> list[WorkflowTask]:
        return [t for t in self.tasks.values() if t.opportunity_id == opportunity_id]
