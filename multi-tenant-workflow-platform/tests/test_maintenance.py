"""Tests for the maintenance lifecycle layer (Marathon Petroleum 00023291)."""
from workflow_platform.maintenance import (
    EntityStore,
    MaintenancePlan,
    OutboundCall,
    RestConnector,
    SolutionPackage,
    SolutionPipeline,
    TableSchema,
    WorkOrder,
)


def _order(order_id="WO-1", priority="medium", hours=8.0, stage="draft"):
    return WorkOrder(order_id, "PUMP-101", "San Antonio", "refining",
                     "Inspect seal", priority, hours, stage=stage)


def test_happy_path_lifecycle():
    order = _order()
    assert order.advance("planned", "planner") == []
    assert order.advance("scheduled", "planner") == []
    assert order.advance("in_progress", "tech") == []
    assert order.complete("tech", 7.5, 420.00) == []
    assert order.stage == "completed"
    assert order.actual_hours == 7.5
    assert order.history[-1].startswith("tech: completed")


def test_invalid_transition_rejected():
    order = _order()
    problems = order.advance("in_progress", "tech")
    assert problems and "cannot move draft -> in_progress" in problems[0]
    assert order.stage == "draft"


def test_high_risk_work_needs_approver():
    order = _order(priority="critical")
    order.advance("planned", "planner")
    order.advance("scheduled", "planner")
    problems = order.advance("in_progress", "tech")
    assert problems and "needs an approver" in problems[0]
    assert order.advance("in_progress", "tech", approver="supervisor") == []
    assert order.approved_by == "supervisor"


def test_complete_only_from_in_progress_and_no_negative_actuals():
    order = _order(stage="planned")
    assert order.complete("tech", 5.0, 100.0) != []
    order.stage = "in_progress"
    assert order.complete("tech", -1.0, 100.0) != []
    assert order.stage == "in_progress"


def test_cancel_from_any_open_stage_and_terminal():
    order = _order()
    assert order.advance("cancelled", "planner") == []
    assert order.advance("planned", "planner") != []
    assert order.stage == "cancelled"


def test_plan_rejects_wrong_asset_or_site_and_budget():
    plan = MaintenancePlan("PLAN-1", "PUMP-101", "San Antonio", crew_hours_per_day=8.0)
    assert plan.add(WorkOrder("WO-9", "PUMP-999", "San Antonio", "refining",
                               "Wrong asset", "low", 2.0)) != []
    assert plan.add(WorkOrder("WO-8", "PUMP-101", "Houston", "refining",
                              "Wrong site", "low", 2.0)) != []
    assert plan.add(_order("WO-1", hours=6.0)) == []
    assert plan.add(_order("WO-2", hours=4.0)) == []
    assert plan.scheduled_hours() == 10.0
    assert plan.fits_budget(days=2) is True
    assert plan.fits_budget(days=1) is False


def test_backlog_orders_critical_first():
    plan = MaintenancePlan("PLAN-1", "PUMP-101", "San Antonio", crew_hours_per_day=8.0)
    plan.add(_order("WO-1", priority="low", hours=2.0))
    plan.add(_order("WO-2", priority="critical", hours=2.0))
    plan.add(_order("WO-3", priority="high", hours=6.0))
    plan.add(_order("WO-4", priority="high", hours=3.0))
    assert [o.work_order_id for o in plan.backlog()] == ["WO-2", "WO-3", "WO-4", "WO-1"]


def test_on_time_rate_counts_completed_work_only():
    plan = MaintenancePlan("PLAN-1", "PUMP-101", "San Antonio", crew_hours_per_day=8.0)
    assert plan.on_time_rate() is None
    first = _order("WO-1", hours=8.0, stage="in_progress")
    second = _order("WO-2", hours=4.0, stage="in_progress")
    plan.add(first)
    plan.add(second)
    first.complete("tech", 7.0, 100.0)   # on time
    second.complete("tech", 6.0, 100.0)  # over estimate
    assert plan.on_time_rate() == 0.5


def test_entity_store_schema_and_security():
    store = EntityStore()
    store.create_table(TableSchema(
        "work_orders",
        required=["title", "business_unit"],
        choices={"priority": ("low", "medium", "high", "critical")},
    ))
    assert store.insert("work_orders", "WO-1",
                        {"title": "Inspect", "business_unit": "refining",
                         "priority": "high"}, "refining") == []
    # Missing required field.
    assert store.insert("work_orders", "WO-2",
                        {"business_unit": "refining", "priority": "low"},
                        "refining") != []
    # Bad choice value.
    assert store.insert("work_orders", "WO-3",
                        {"title": "Fix", "business_unit": "refining",
                         "priority": "urgent"}, "refining") != []
    # Another unit cannot write a refining row; admin can.
    assert store.insert("work_orders", "WO-4",
                        {"title": "Fix", "business_unit": "refining",
                         "priority": "low"}, "marketing") != []
    assert store.insert("work_orders", "WO-4",
                        {"title": "Fix", "business_unit": "refining",
                         "priority": "low"}, "*") == []
    # Cross-unit update blocked; same-unit update works and is audited.
    assert store.update("work_orders", "WO-1", {"priority": "low"}, "marketing") != []
    assert store.update("work_orders", "WO-1", {"priority": "low"}, "refining") == []
    assert store.get("work_orders", "WO-1")["priority"] == "low"
    assert len(store.list_by_unit("work_orders", "refining")) == 2
    assert store.audit[0] == "insert work_orders/WO-1 by refining"


def test_rest_connector_records_calls_and_dedupes_by_key():
    connector = RestConnector("cmms", "https://cmms.example.test/api")
    first = connector.call("POST", "/workorders",
                           {"id": "WO-1"}, idempotency_key="k-1")
    assert isinstance(first, OutboundCall)
    assert first.url == "https://cmms.example.test/api/workorders"
    retry = connector.call("POST", "/workorders",
                           {"id": "WO-1"}, idempotency_key="k-1")
    assert retry is first
    assert len(connector.sent) == 1
    assert connector.call("FETCH", "/workorders", {}) != ""  # unsupported method
    assert len(connector.calls_to("/workorders")) == 1


def test_pipeline_promotes_one_step_with_gates():
    pipeline = SolutionPipeline()
    package = SolutionPackage("maintenance-app", "1.4.0",
                              ["work-order-app", "dataverse-tables"])
    # Cannot skip dev -> prod.
    assert pipeline.promote(package, "prod") != []
    # Test needs passing tests.
    assert pipeline.promote(package, "test") != []
    package.tests_passed = True
    assert pipeline.promote(package, "test") == []
    assert package.environment == "test"
    # Prod needs approval.
    assert pipeline.promote(package, "prod") != []
    package.approved = True
    assert pipeline.promote(package, "prod") == []
    assert pipeline.deployments == [
        "maintenance-app v1.4.0 -> test",
        "maintenance-app v1.4.0 -> prod",
    ]


def test_pipeline_rejects_empty_or_duplicate_solution():
    pipeline = SolutionPipeline()
    empty = SolutionPackage("empty-app", "0.1.0", [], tests_passed=True)
    assert pipeline.promote(empty, "test") != []
    dupes = SolutionPackage("dupe-app", "0.1.0", ["a", "a"], tests_passed=True)
    assert pipeline.promote(dupes, "test") != []
