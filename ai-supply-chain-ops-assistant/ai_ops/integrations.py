"""Enterprise integrations with access control and cost/latency tracking.

The assistant does not talk to enterprise systems directly: every call goes
through this gateway, which enforces three rules the real product needs.

1. Access permissions — each enterprise system offers a fixed set of
   operations, and each caller role (operator, supervisor, admin) holds a
   fixed set of scopes. A call is refused when the system does not offer
   the operation or the caller's role does not hold its scope.
2. Human review — write operations (create a purchase order, book an
   expedite) only run against a workflow task a human has approved. A
   draft, rejected, or unknown task refuses the call.
3. Cost and latency — every successful call records its (seeded,
   deterministic) latency and cost, so the eval harness can balance answer
   quality, task completion, latency, and cost instead of guessing.

All systems and data are seeded stand-ins: no real enterprise API is
called and no real order is ever placed.
"""

# Enterprise systems the assistant can reach, with the operations each
# offers and the seeded latency (ms) and cost (arbitrary units) per call.
SYSTEMS = {
    "wms": {
        "name": "Warehouse Management System",
        "operations": {"read_inventory", "read_orders"},
        "latency_ms": 42,
        "cost_units": 1,
    },
    "erp": {
        "name": "Enterprise Resource Planning",
        "operations": {"read_inventory", "read_suppliers", "create_purchase_order"},
        "latency_ms": 87,
        "cost_units": 2,
    },
    "carrier-api": {
        "name": "Carrier API",
        "operations": {"read_shipment_status", "book_expedite"},
        "latency_ms": 120,
        "cost_units": 3,
    },
    "identity": {
        "name": "Identity Provider",
        "operations": {"read_user_roles"},
        "latency_ms": 18,
        "cost_units": 1,
    },
}

# Write operations: they change something outside the assistant, so they
# always need an approved human-reviewed task.
WRITE_OPERATIONS = {"create_purchase_order", "book_expedite"}

# Scopes held by each caller role.
ROLE_SCOPES = {
    "operator": {
        "read_inventory",
        "read_orders",
        "read_shipment_status",
        "read_suppliers",
        "read_user_roles",
    },
    "supervisor": {
        "read_inventory",
        "read_orders",
        "read_shipment_status",
        "read_suppliers",
        "read_user_roles",
        "create_purchase_order",
        "book_expedite",
    },
    "admin": {
        "read_inventory",
        "read_orders",
        "read_shipment_status",
        "read_suppliers",
        "read_user_roles",
        "create_purchase_order",
        "book_expedite",
    },
}


from .workflows import draft_reorders


def _percentile(sorted_values, pct):
    """Nearest-rank percentile of a non-empty sorted list."""
    if not sorted_values:
        return None
    index = max(0, int(-(-pct * len(sorted_values) // 100)) - 1)
    return sorted_values[index]


class IntegrationGateway:
    """Routes assistant calls to enterprise systems behind access control."""

    def __init__(self):
        self.calls = []

    def call(self, system, operation, caller_role, payload=None, approval_task=None, store=None):
        """Make one gated call. Returns a result dict; refused calls carry
        ok=False and a plain-word reason, and are recorded as refused."""
        record = {
            "system": system,
            "operation": operation,
            "role": caller_role,
            "ok": False,
            "latency_ms": None,
            "cost_units": 0,
        }
        spec = SYSTEMS.get(system)
        if spec is None:
            record["error"] = f"unknown system {system}"
            self.calls.append(record)
            return record
        if operation not in spec["operations"]:
            record["error"] = f"{system} does not offer {operation}"
            self.calls.append(record)
            return record
        if caller_role not in ROLE_SCOPES:
            record["error"] = f"unknown role {caller_role}"
            self.calls.append(record)
            return record
        if operation not in ROLE_SCOPES[caller_role]:
            record["error"] = f"forbidden: role {caller_role} lacks scope {operation}"
            self.calls.append(record)
            return record
        if operation in WRITE_OPERATIONS:
            task = store.tasks.get(approval_task) if store is not None and approval_task else None
            if task is None:
                record["error"] = f"refused: {operation} needs an approved task, none given"
                self.calls.append(record)
                return record
            if task["status"] != "approved":
                record["error"] = (
                    f"refused: {operation} needs an approved task, "
                    f"{approval_task} is {task['status']}"
                )
                self.calls.append(record)
                return record
        record["ok"] = True
        record["latency_ms"] = spec["latency_ms"]
        record["cost_units"] = spec["cost_units"]
        record["result"] = {
            "system": spec["name"],
            "operation": operation,
            "payload": payload or {},
            "approval_task": approval_task if operation in WRITE_OPERATIONS else None,
        }
        self.calls.append(record)
        return record

    def usage_summary(self):
        """Latency/cost summary over successful calls only.

        Returns totals plus p50/p95 latency, so an eval can weigh speed and
        cost against answer quality instead of treating them as free.
        """
        done = [c for c in self.calls if c["ok"]]
        latencies = sorted(c["latency_ms"] for c in done)
        by_system = {}
        for call in done:
            by_system[call["system"]] = by_system.get(call["system"], 0) + 1
        return {
            "total_calls": len(self.calls),
            "successful_calls": len(done),
            "refused_calls": len(self.calls) - len(done),
            "calls_by_system": by_system,
            "total_cost_units": sum(c["cost_units"] for c in done),
            "p50_latency_ms": _percentile(latencies, 50),
            "p95_latency_ms": _percentile(latencies, 95),
        }


def demo_calls(gateway, store):
    """Run a fixed, seeded set of gateway calls for the demo.

    An operator reads inventory, a supervisor books an expedite against an
    approved task, and an operator is refused the same write — the three
    behaviours the access-control design has to show.
    """
    gateway.call("wms", "read_inventory", "operator", {"sku": "PET-FOOD-001"})
    gateway.call("erp", "create_purchase_order", "operator", {"sku": "PET-FOOD-001", "qty": 50})
    tasks, _ = draft_reorders(store)
    approved = store.review(tasks[0]["id"], approve=True, reviewer="supervisor-demo")
    gateway.call(
        "carrier-api", "book_expedite", "supervisor",
        {"sku": "PET-FOOD-001", "carrier": "FASTFREIGHT"},
        approval_task=approved["id"], store=store,
    )
    return gateway.usage_summary()
