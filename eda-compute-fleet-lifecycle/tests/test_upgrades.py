"""Tests for staged upgrade rollouts with canary gates and rollback."""

from fleet_lifecycle.node import FleetNode, LifecycleState
from fleet_lifecycle.upgrades import UpgradeRollout


def _fleet(count: int) -> list[FleetNode]:
    nodes = []
    for i in range(count):
        node = FleetNode(
            node_id=f"n{i}",
            hostname=f"n{i}",
            site="us-west-1",
            os_version="ubuntu-22.04.3",
            state=LifecycleState.IN_SERVICE,
            heartbeat_age_s=10,
            disk_free_gb=500.0,
        )
        nodes.append(node)
    return nodes


def test_full_rollout_upgrades_everyone():
    nodes = _fleet(6)
    result = UpgradeRollout(nodes, "ubuntu-24.04.1", canary_size=1, batch_size=2).run()
    assert result.completed
    assert result.upgraded_total == 6
    assert result.failed_total == 0
    assert all(n.os_version == "ubuntu-24.04.1" for n in nodes)


def test_canary_failure_stops_rollout_and_rolls_back():
    nodes = _fleet(6)
    result = UpgradeRollout(nodes, "ubuntu-24.04.1", canary_size=1, batch_size=2).run(
        fail_after_upgrade={"n0"}
    )
    assert not result.completed
    assert "batch 0" in result.stopped_reason
    assert result.failed_total == 1
    assert result.rolled_back_total == 1
    assert nodes[0].os_version == "ubuntu-22.04.3"  # rolled back
    assert all(n.os_version == "ubuntu-22.04.3" for n in nodes[1:])  # never touched


def test_later_batch_failure_keeps_earlier_upgrades():
    nodes = _fleet(6)
    result = UpgradeRollout(nodes, "ubuntu-24.04.1", canary_size=1, batch_size=2).run(
        fail_after_upgrade={"n1", "n2"}
    )
    assert not result.completed
    assert result.upgraded_total == 1  # canary n0 stayed upgraded
    assert nodes[0].os_version == "ubuntu-24.04.1"
    assert nodes[1].os_version == "ubuntu-22.04.3"
    assert nodes[2].os_version == "ubuntu-22.04.3"


def test_single_failure_below_threshold_does_not_stop_rollout():
    nodes = _fleet(6)
    result = UpgradeRollout(
        nodes, "ubuntu-24.04.1", canary_size=1, batch_size=4, max_batch_failure_fraction=0.5
    ).run(fail_after_upgrade={"n2"})
    assert result.completed
    assert result.upgraded_total == 5
    assert result.failed_total == 1


def test_non_in_service_nodes_are_skipped():
    nodes = _fleet(3)
    nodes[2].state = LifecycleState.DRAINING
    result = UpgradeRollout(nodes, "ubuntu-24.04.1", canary_size=1, batch_size=2).run()
    assert result.completed
    assert result.upgraded_total == 2
    assert nodes[2].os_version == "ubuntu-22.04.3"


def test_invalid_parameters_rejected():
    nodes = _fleet(2)
    import pytest

    with pytest.raises(ValueError):
        UpgradeRollout(nodes, "v2", canary_size=0)
    with pytest.raises(ValueError):
        UpgradeRollout(nodes, "v2", max_batch_failure_fraction=0)
