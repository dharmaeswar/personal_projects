"""Maintenance lifecycle workflows for an enterprise asset platform.

Built for a Senior Software Engineer, Full Stack .NET / Azure / Power
Platform role (Marathon Petroleum, req 00023291): the posting modernises
the end-to-end maintenance lifecycle through a unified, data-driven
platform - intelligent workflows, real-time data capture, and system
integrations. This is that shape, modelled in Python on top of the
platform's existing workflow engine:

- Work orders move through a guarded lifecycle (plan -> schedule ->
  execute -> close) with approval gates for high-risk work.
- An entity store models the Dataverse idea - typed tables, required
  fields, choice fields, and row-level security by business unit - with
  an audit trail on every write.
- REST-style connectors are deterministic stand-ins that record what
  would be sent, so every integration behaviour is testable offline.
- A solution pipeline models ALM: a versioned solution package is
  exported, validated, and promoted dev -> test -> prod behind gates.

All data is synthetic. No real Power Platform, Dataverse, or Azure
service is involved, no network calls are made, and nothing here claims
production Power Platform, C#, or .NET experience.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Work-order lifecycle
# ---------------------------------------------------------------------------

WORK_ORDER_STAGES = (
    "draft",
    "planned",
    "scheduled",
    "in_progress",
    "completed",
    "closed",
)

# Allowed forward transitions; "cancelled" is reachable from any open stage.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("planned", "cancelled"),
    "planned": ("scheduled", "cancelled"),
    "scheduled": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": ("closed",),
    "closed": (),
    "cancelled": (),
}

HIGH_RISK_PRIORITIES = ("critical", "high")


@dataclass
class WorkOrder:
    work_order_id: str
    asset_id: str
    site: str
    business_unit: str
    title: str
    priority: str  # low | medium | high | critical
    estimated_hours: float
    stage: str = "draft"
    approved_by: str | None = None
    actual_hours: float | None = None
    actual_cost: float | None = None
    history: list[str] = field(default_factory=list)

    def validate(self) -> list[str]:
        problems: list[str] = []
        if self.priority not in ("low", "medium", "high", "critical"):
            problems.append(f"work order {self.work_order_id}: unknown priority {self.priority!r}")
        if self.estimated_hours <= 0:
            problems.append(f"work order {self.work_order_id}: estimated hours must be positive")
        if self.stage not in WORK_ORDER_STAGES + ("cancelled",):
            problems.append(f"work order {self.work_order_id}: unknown stage {self.stage!r}")
        return problems

    def advance(self, to_stage: str, actor: str, approver: str | None = None) -> list[str]:
        """Move the work order one step. Returns problems; empty means moved."""
        problems: list[str] = []
        if to_stage not in ALLOWED_TRANSITIONS.get(self.stage, ()):
            problems.append(
                f"work order {self.work_order_id}: cannot move {self.stage} -> {to_stage}"
            )
            return problems
        if (
            to_stage == "in_progress"
            and self.priority in HIGH_RISK_PRIORITIES
            and not approver
        ):
            problems.append(
                f"work order {self.work_order_id}: {self.priority} work needs an approver "
                "before execution starts"
            )
            return problems
        if to_stage == "in_progress" and approver:
            self.approved_by = approver
        self.stage = to_stage
        self.history.append(f"{actor}: {to_stage}")
        return []

    def complete(self, actor: str, actual_hours: float, actual_cost: float) -> list[str]:
        """Record actuals and move in_progress -> completed."""
        if self.stage != "in_progress":
            return [
                f"work order {self.work_order_id}: only in-progress work can complete "
                f"(stage is {self.stage})"
            ]
        if actual_hours < 0 or actual_cost < 0:
            return [f"work order {self.work_order_id}: actuals cannot be negative"]
        self.actual_hours = actual_hours
        self.actual_cost = actual_cost
        self.stage = "completed"
        self.history.append(f"{actor}: completed ({actual_hours}h, ${actual_cost:,.2f})")
        return []


@dataclass
class MaintenancePlan:
    """A plan groups work orders for one asset inside a crew-hour budget."""

    plan_id: str
    asset_id: str
    site: str
    crew_hours_per_day: float
    work_orders: list[WorkOrder] = field(default_factory=list)

    def add(self, order: WorkOrder) -> list[str]:
        problems = order.validate()
        if order.asset_id != self.asset_id:
            problems.append(
                f"plan {self.plan_id}: work order {order.work_order_id} belongs to "
                f"asset {order.asset_id}, not {self.asset_id}"
            )
        if order.site != self.site:
            problems.append(
                f"plan {self.plan_id}: work order {order.work_order_id} is at "
                f"{order.site}, not {self.site}"
            )
        if problems:
            return problems
        self.work_orders.append(order)
        return []

    def scheduled_hours(self) -> float:
        return sum(o.estimated_hours for o in self.work_orders if o.stage != "cancelled")

    def fits_budget(self, days: int) -> bool:
        return self.scheduled_hours() <= self.crew_hours_per_day * days

    def backlog(self) -> list[WorkOrder]:
        """Open work ordered critical-first, then by estimated hours descending."""
        rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        open_orders = [o for o in self.work_orders if o.stage not in ("closed", "cancelled")]
        return sorted(open_orders, key=lambda o: (rank[o.priority], -o.estimated_hours))

    def on_time_rate(self) -> float | None:
        """Share of completed work finished at or under estimate; None if none done."""
        done = [o for o in self.work_orders if o.stage in ("completed", "closed")
                and o.actual_hours is not None]
        if not done:
            return None
        on_time = sum(1 for o in done if o.actual_hours <= o.estimated_hours)
        return on_time / len(done)


# ---------------------------------------------------------------------------
# Entity store (Dataverse-like typed tables with row-level security)
# ---------------------------------------------------------------------------

@dataclass
class TableSchema:
    name: str
    required: list[str]
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)


class EntityStore:
    """Typed in-memory tables with schema checks, audit trail, and security.

    Row-level rule: a writer may write rows of their own business unit;
    an admin (business_unit="*") may write any row. Reads are open.
    """

    def __init__(self) -> None:
        self._schemas: dict[str, TableSchema] = {}
        self._rows: dict[str, dict[str, dict]] = {}
        self.audit: list[str] = []

    def create_table(self, schema: TableSchema) -> None:
        self._schemas[schema.name] = schema
        self._rows.setdefault(schema.name, {})

    def insert(self, table: str, row_id: str, row: dict, actor_unit: str) -> list[str]:
        schema = self._schemas.get(table)
        if schema is None:
            return [f"entity store: unknown table {table!r}"]
        if row_id in self._rows[table]:
            return [f"entity store: {table}/{row_id} already exists"]
        problems = self._check_row(schema, row)
        if actor_unit != "*" and row.get("business_unit") != actor_unit:
            problems.append(
                f"entity store: unit {actor_unit} cannot write a {row.get('business_unit')} row"
            )
        if problems:
            return problems
        self._rows[table][row_id] = dict(row)
        self.audit.append(f"insert {table}/{row_id} by {actor_unit}")
        return []

    def update(self, table: str, row_id: str, changes: dict, actor_unit: str) -> list[str]:
        existing = self._rows.get(table, {}).get(row_id)
        if existing is None:
            return [f"entity store: {table}/{row_id} not found"]
        if actor_unit != "*" and existing.get("business_unit") != actor_unit:
            return [f"entity store: unit {actor_unit} cannot update a "
                    f"{existing.get('business_unit')} row"]
        merged = {**existing, **changes}
        problems = self._check_row(self._schemas[table], merged)
        if problems:
            return problems
        self._rows[table][row_id] = merged
        self.audit.append(f"update {table}/{row_id} by {actor_unit}")
        return []

    def get(self, table: str, row_id: str) -> dict | None:
        row = self._rows.get(table, {}).get(row_id)
        return dict(row) if row is not None else None

    def list_by_unit(self, table: str, business_unit: str) -> list[dict]:
        return [dict(r) for r in self._rows.get(table, {}).values()
                if r.get("business_unit") == business_unit]

    @staticmethod
    def _check_row(schema: TableSchema, row: dict) -> list[str]:
        problems: list[str] = []
        for col in schema.required:
            if row.get(col) in (None, ""):
                problems.append(f"entity store: {schema.name} row missing required {col!r}")
        for col, allowed in schema.choices.items():
            if col in row and row[col] not in allowed:
                problems.append(
                    f"entity store: {schema.name} row has invalid {col} {row[col]!r} "
                    f"(allowed: {', '.join(allowed)})"
                )
        return problems


# ---------------------------------------------------------------------------
# REST-style connectors (deterministic stand-ins, no network)
# ---------------------------------------------------------------------------

@dataclass
class OutboundCall:
    method: str
    url: str
    payload: dict
    idempotency_key: str | None = None


class RestConnector:
    """Records what would be sent to an external system.

    A retried call with the same idempotency key returns the original
    recorded call instead of sending a duplicate.
    """

    def __init__(self, name: str, base_url: str) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.sent: list[OutboundCall] = []
        self._seen_keys: dict[str, OutboundCall] = {}

    def call(self, method: str, path: str, payload: dict,
             idempotency_key: str | None = None) -> OutboundCall | str:
        if idempotency_key and idempotency_key in self._seen_keys:
            return self._seen_keys[idempotency_key]
        if method not in ("GET", "POST", "PATCH", "DELETE"):
            return f"connector {self.name}: unsupported method {method!r}"
        call = OutboundCall(method, f"{self.base_url}{path}", dict(payload), idempotency_key)
        self.sent.append(call)
        if idempotency_key:
            self._seen_keys[idempotency_key] = call
        return call

    def calls_to(self, path_prefix: str) -> list[OutboundCall]:
        return [c for c in self.sent if c.url.startswith(f"{self.base_url}{path_prefix}")]


# ---------------------------------------------------------------------------
# Solution pipeline (ALM: export -> validate -> promote)
# ---------------------------------------------------------------------------

@dataclass
class SolutionPackage:
    name: str
    version: str
    components: list[str]
    environment: str = "dev"  # dev | test | prod
    tests_passed: bool = False
    approved: bool = False

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.components:
            problems.append(f"solution {self.name}: no components to deploy")
        if len(set(self.components)) != len(self.components):
            problems.append(f"solution {self.name}: duplicate components")
        if not self.version:
            problems.append(f"solution {self.name}: version is required")
        return problems


ENVIRONMENTS = ("dev", "test", "prod")


class SolutionPipeline:
    """Promotes a solution package through environments behind gates."""

    def __init__(self) -> None:
        self.deployments: list[str] = []

    def promote(self, package: SolutionPackage, target: str) -> list[str]:
        problems = package.validate()
        if target not in ENVIRONMENTS:
            problems.append(f"pipeline: unknown environment {target!r}")
            return problems
        current = ENVIRONMENTS.index(package.environment)
        wanted = ENVIRONMENTS.index(target)
        if wanted != current + 1:
            problems.append(
                f"pipeline: cannot promote {package.name} {package.environment} -> "
                f"{target}; promotions move one environment at a time"
            )
            return problems
        if target in ("test", "prod") and not package.tests_passed:
            problems.append(
                f"pipeline: {package.name} v{package.version} cannot enter {target} "
                "until its tests pass"
            )
        if target == "prod" and not package.approved:
            problems.append(
                f"pipeline: {package.name} v{package.version} needs approval before prod"
            )
        if problems:
            return problems
        package.environment = target
        self.deployments.append(f"{package.name} v{package.version} -> {target}")
        return []
