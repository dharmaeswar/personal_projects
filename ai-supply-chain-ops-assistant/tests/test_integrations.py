"""Tests for ai_ops.integrations — enterprise gateway access control."""

import pytest

from ai_ops.integrations import IntegrationGateway, ROLE_SCOPES, SYSTEMS
from ai_ops.workflows import WorkflowStore, draft_reorders


def _approved_task(store):
    tasks, _ = draft_reorders(store)
    return store.review(tasks[0]["id"], approve=True, reviewer="supervisor-test")


def _draft_task(store):
    tasks, _ = draft_reorders(store)
    return tasks[0]


def test_operator_read_allowed():
    gw = IntegrationGateway()
    result = gw.call("wms", "read_inventory", "operator", {"sku": "PET-FOOD-001"})
    assert result["ok"] is True
    assert result["latency_ms"] == 42
    assert result["cost_units"] == 1
    assert result["result"]["system"] == "Warehouse Management System"


def test_operator_write_forbidden_by_role():
    gw = IntegrationGateway()
    result = gw.call("erp", "create_purchase_order", "operator", {"sku": "PET-FOOD-001"})
    assert result["ok"] is False
    assert "forbidden" in result["error"]
    assert "create_purchase_order" in result["error"]


def test_supervisor_write_with_approved_task():
    gw = IntegrationGateway()
    store = WorkflowStore()
    task = _approved_task(store)
    result = gw.call(
        "erp", "create_purchase_order", "supervisor",
        {"sku": "PET-FOOD-001", "qty": 50},
        approval_task=task["id"], store=store,
    )
    assert result["ok"] is True
    assert result["result"]["approval_task"] == task["id"]
    assert result["latency_ms"] == 87


def test_write_without_approval_task_refused():
    gw = IntegrationGateway()
    store = WorkflowStore()
    result = gw.call(
        "carrier-api", "book_expedite", "supervisor",
        {"sku": "PET-FOOD-001"}, store=store,
    )
    assert result["ok"] is False
    assert "approved task" in result["error"]


def test_write_with_draft_task_refused():
    gw = IntegrationGateway()
    store = WorkflowStore()
    task = _draft_task(store)
    assert task["status"] == "draft"
    result = gw.call(
        "erp", "create_purchase_order", "supervisor", {"sku": "PET-FOOD-001"},
        approval_task=task["id"], store=store,
    )
    assert result["ok"] is False
    assert "is draft" in result["error"]


def test_write_with_rejected_task_refused():
    gw = IntegrationGateway()
    store = WorkflowStore()
    tasks, _ = draft_reorders(store)
    store.review(tasks[0]["id"], approve=False, reviewer="supervisor-test")
    result = gw.call(
        "erp", "create_purchase_order", "supervisor", {"sku": "PET-FOOD-001"},
        approval_task=tasks[0]["id"], store=store,
    )
    assert result["ok"] is False
    assert "is rejected" in result["error"]


def test_write_with_unknown_task_refused():
    gw = IntegrationGateway()
    store = WorkflowStore()
    result = gw.call(
        "erp", "create_purchase_order", "supervisor", {"sku": "PET-FOOD-001"},
        approval_task="TASK-9999", store=store,
    )
    assert result["ok"] is False
    assert "none given" in result["error"] or "unknown" in result["error"].lower() or "approved task" in result["error"]


def test_unknown_system_refused():
    gw = IntegrationGateway()
    result = gw.call("crm", "read_inventory", "admin")
    assert result["ok"] is False
    assert "unknown system crm" in result["error"]


def test_operation_not_offered_by_system():
    gw = IntegrationGateway()
    result = gw.call("wms", "create_purchase_order", "admin")
    assert result["ok"] is False
    assert "does not offer" in result["error"]


def test_unknown_role_refused():
    gw = IntegrationGateway()
    result = gw.call("wms", "read_inventory", "auditor")
    assert result["ok"] is False
    assert "unknown role auditor" in result["error"]


def test_admin_can_do_everything_offered():
    gw = IntegrationGateway()
    store = WorkflowStore()
    task = _approved_task(store)
    for system, spec in SYSTEMS.items():
        for operation in spec["operations"]:
            kwargs = {}
            if operation in ("create_purchase_order", "book_expedite"):
                kwargs = {"approval_task": task["id"], "store": store}
            result = gw.call(system, operation, "admin", **kwargs)
            assert result["ok"] is True, f"admin {operation} on {system} should succeed"


def test_usage_summary_counts_and_cost():
    gw = IntegrationGateway()
    store = WorkflowStore()
    task = _approved_task(store)
    gw.call("wms", "read_inventory", "operator")
    gw.call("erp", "create_purchase_order", "supervisor", approval_task=task["id"], store=store)
    gw.call("erp", "create_purchase_order", "operator")  # refused, costs nothing
    summary = gw.usage_summary()
    assert summary["total_calls"] == 3
    assert summary["successful_calls"] == 2
    assert summary["refused_calls"] == 1
    assert summary["calls_by_system"] == {"wms": 1, "erp": 1}
    assert summary["total_cost_units"] == 1 + 2


def test_usage_summary_latency_percentiles():
    gw = IntegrationGateway()
    gw.call("identity", "read_user_roles", "operator")   # 18 ms
    gw.call("wms", "read_inventory", "operator")         # 42 ms
    gw.call("erp", "read_inventory", "operator")         # 87 ms
    gw.call("carrier-api", "read_shipment_status", "operator")  # 120 ms
    summary = gw.usage_summary()
    assert summary["p50_latency_ms"] == 42
    assert summary["p95_latency_ms"] == 120


def test_usage_summary_empty_gateway():
    gw = IntegrationGateway()
    summary = gw.usage_summary()
    assert summary["total_calls"] == 0
    assert summary["successful_calls"] == 0
    assert summary["total_cost_units"] == 0
    assert summary["p50_latency_ms"] is None
    assert summary["p95_latency_ms"] is None


def test_role_scopes_match_systems():
    # Every operation any system offers is held by at least one role, so no
    # operation is unreachable by design.
    offered = set()
    for spec in SYSTEMS.values():
        offered |= spec["operations"]
    held = set()
    for scopes in ROLE_SCOPES.values():
        held |= scopes
    assert offered <= held
