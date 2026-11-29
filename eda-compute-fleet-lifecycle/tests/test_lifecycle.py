"""Tests for the fleet lifecycle state machine."""

import pytest

from fleet_lifecycle.lifecycle import IllegalTransitionError, LifecycleManager
from fleet_lifecycle.node import FleetNode, LifecycleState


def _node(**kwargs):
    defaults = dict(node_id="n1", hostname="n1", site="us-west-1")
    defaults.update(kwargs)
    return FleetNode(**defaults)


def test_happy_path_provision_enroll_activate():
    node = _node()
    manager = LifecycleManager([node])
    manager.provision(node, "ubuntu-22.04.3")
    assert node.state is LifecycleState.PROVISIONING
    manager.enroll(node, "slurm")
    assert node.state is LifecycleState.ENROLLED
    assert node.scheduler_enrolled
    manager.activate(node)
    assert node.state is LifecycleState.IN_SERVICE


def test_illegal_transition_raises():
    node = _node()
    manager = LifecycleManager([node])
    with pytest.raises(IllegalTransitionError):
        manager.activate(node)  # unprovisioned -> in_service is not allowed


def test_drain_and_return_to_service():
    node = _node(heartbeat_age_s=10, disk_free_gb=500.0)
    manager = LifecycleManager([node])
    manager.provision(node, "ubuntu-22.04.3")
    manager.enroll(node, "slurm")
    manager.activate(node)
    manager.drain(node, "planned maintenance")
    assert node.state is LifecycleState.DRAINING
    manager.return_to_service(node)
    assert node.state is LifecycleState.IN_SERVICE


def test_return_to_service_refuses_unhealthy_node():
    node = _node(gpu_errors=3, heartbeat_age_s=10)
    manager = LifecycleManager([node])
    manager.provision(node, "ubuntu-22.04.3")
    manager.enroll(node, "slurm")
    manager.activate(node)
    manager.start_remediation(node, "gpu errors")
    with pytest.raises(IllegalTransitionError):
        manager.return_to_service(node)


def test_quarantine_and_decommission():
    node = _node()
    manager = LifecycleManager([node])
    manager.provision(node, "ubuntu-22.04.3")
    manager.enroll(node, "slurm")
    manager.activate(node)
    manager.quarantine(node, "unrepairable hardware")
    assert node.state is LifecycleState.QUARANTINED
    assert not node.scheduler_enrolled
    manager.decommission(node, "end of life")
    assert node.state is LifecycleState.DECOMMISSIONED
    with pytest.raises(IllegalTransitionError):
        manager.activate(node)


def test_fleet_summary_counts_states():
    a = _node(node_id="a", hostname="a")
    b = _node(node_id="b", hostname="b")
    manager = LifecycleManager([a, b])
    manager.provision(a, "ubuntu-22.04.3")
    summary = manager.fleet_summary()
    assert summary["provisioning"] == 1
    assert summary["unprovisioned"] == 1
    assert summary["in_service"] == 0
