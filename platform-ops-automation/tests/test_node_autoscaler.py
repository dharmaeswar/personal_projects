"""Tests for ops.node_autoscaler — Karpenter-style node autoscaling.

Synthetic inputs only; no real cluster is contacted.
"""

from ops.node_autoscaler import (
    Node,
    NodePool,
    Pod,
    best_fit_node,
    cheapest_pool_for,
    generate_synthetic_fleet,
    plan_consolidation,
    plan_scale_out,
    summarize_plan,
)


def _pools():
    return [
        NodePool("small", 2.0, 4.0, 0.10),
        NodePool("large", 8.0, 32.0, 0.40),
    ]


def _node(name, cpu, mem, pods=None, cost=0.10, pool="small"):
    return Node(name, pool, cpu, mem, cost, pods=list(pods or []))


def test_best_fit_picks_tightest_node():
    roomy = _node("roomy", 8.0, 32.0, pods=[Pod("a", 1.0, 2.0)], cost=0.40, pool="large")
    tight = _node("tight", 2.0, 4.0, pods=[Pod("b", 1.0, 2.0)])
    assert best_fit_node(Pod("new", 0.5, 1.0), [roomy, tight]).name == "tight"


def test_best_fit_returns_none_when_nothing_fits():
    node = _node("full", 2.0, 4.0, pods=[Pod("a", 2.0, 4.0)])
    assert best_fit_node(Pod("new", 0.5, 1.0), [node]) is None


def test_cheapest_pool_for_picks_cheapest_fitting():
    assert cheapest_pool_for(Pod("p", 1.0, 2.0), _pools()).name == "small"
    assert cheapest_pool_for(Pod("p", 4.0, 8.0), _pools()).name == "large"
    assert cheapest_pool_for(Pod("p", 16.0, 64.0), _pools()) is None


def test_scale_out_places_on_existing_node_first():
    nodes = [_node("n1", 4.0, 16.0, pods=[Pod("a", 1.0, 2.0)])]
    result = plan_scale_out([Pod("b", 1.0, 2.0)], nodes, _pools())
    assert result["provisions"] == []
    assert result["unplaceable"] == []
    assert result["placements"] == [{"pod": "b", "node": "n1", "provisioned": False}]
    assert result["hourly_cost_added"] == 0.0


def test_scale_out_provisions_cheapest_fitting_pool():
    nodes = [_node("n1", 2.0, 4.0, pods=[Pod("a", 2.0, 4.0)])]
    result = plan_scale_out([Pod("b", 1.0, 2.0)], nodes, _pools())
    assert len(result["provisions"]) == 1
    assert result["provisions"][0]["pool"] == "small"
    assert result["placements"][0]["provisioned"] is True
    assert result["hourly_cost_added"] == 0.10
    assert len(result["new_nodes"]) == 1


def test_scale_out_packs_later_pods_onto_provisioned_node():
    nodes = []
    result = plan_scale_out(
        [Pod("a", 1.0, 2.0), Pod("b", 1.0, 2.0)], nodes, _pools()
    )
    assert len(result["provisions"]) == 1  # second pod packs onto the first node
    assert len(result["placements"]) == 2


def test_scale_out_reports_unplaceable_pod():
    result = plan_scale_out([Pod("huge", 16.0, 64.0)], [], _pools())
    assert result["unplaceable"] == ["huge"]
    assert result["placements"] == []
    assert result["provisions"] == []


def test_scale_out_priority_order():
    nodes = [_node("n1", 2.0, 4.0, pods=[Pod("a", 1.0, 2.0)])]
    low = Pod("low", 1.0, 2.0, priority=0)
    high = Pod("high", 1.0, 2.0, priority=10)
    result = plan_scale_out([low, high], nodes, _pools())
    assert result["placements"][0]["pod"] == "high"


def test_consolidation_removes_underused_node():
    busy = _node("busy", 4.0, 16.0, pods=[Pod("a", 1.0, 2.0)], cost=0.20)
    idle = _node("idle", 4.0, 16.0, pods=[Pod("b", 0.5, 1.0)], cost=0.20)
    result = plan_consolidation([busy, idle])
    assert [r["node"] for r in result["removed"]] == ["idle"]
    assert result["hourly_savings"] == 0.20
    assert result["removed"][0]["pods_moved"] == [{"pod": "b", "to_node": "busy"}]
    assert idle.pods == []


def test_consolidation_keeps_busy_node():
    busy = _node("busy", 4.0, 16.0, pods=[Pod("a", 3.0, 12.0)], cost=0.20)
    result = plan_consolidation([busy])
    assert result["removed"] == []
    assert result["kept"] == ["busy"]


def test_consolidation_respects_do_not_disrupt():
    busy = _node("busy", 8.0, 32.0, pods=[Pod("a", 5.0, 8.0)], cost=0.40, pool="large")
    pinned = _node(
        "pinned", 4.0, 16.0,
        pods=[Pod("db", 0.5, 1.0, do_not_disrupt=True)], cost=0.20,
    )
    result = plan_consolidation([busy, pinned])
    assert result["removed"] == []
    assert set(result["kept"]) == {"busy", "pinned"}


def test_consolidation_keeps_node_when_pods_do_not_fit_elsewhere():
    small = _node("small", 2.0, 4.0, pods=[Pod("a", 1.0, 2.0)], cost=0.10)
    other = _node("other", 2.0, 4.0, pods=[Pod("b", 1.5, 3.0)], cost=0.10)
    result = plan_consolidation([small, other])
    assert result["removed"] == []
    assert set(result["kept"]) == {"small", "other"}
    assert len(small.pods) == 1 and len(other.pods) == 1  # no partial moves


def test_node_utilization():
    node = _node("n", 4.0, 16.0, pods=[Pod("a", 1.0, 4.0)])
    cpu, mem = node.utilization()
    assert cpu == 0.25
    assert mem == 0.25


def test_synthetic_fleet_end_to_end():
    nodes, pools, pending = generate_synthetic_fleet()
    scale_out = plan_scale_out(pending, nodes, pools)
    assert len(scale_out["placements"]) == 3
    assert scale_out["unplaceable"] == []
    consolidation = plan_consolidation(nodes)
    assert [r["node"] for r in consolidation["removed"]] == ["node-d"]
    assert consolidation["hourly_savings"] == 0.20
    summary = summarize_plan(scale_out, consolidation)
    assert "Scale-out:" in summary
    assert "Consolidation:" in summary
