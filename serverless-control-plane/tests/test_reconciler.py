"""Tests for the reconciler and the simulated providers."""
import pytest

from control_plane.models import CloudProvider, Project, ProjectState
from control_plane.providers import ProviderError, SimulatedProvider
from control_plane.reconciler import MAX_RETRIES, reconcile, reconcile_all


def make_project(name="demo", provider=CloudProvider.AWS):
    return Project(name=name, provider=provider, region="us-east-1")


def test_reconcile_provisions_draft_to_active():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    actions = reconcile(p, provider)
    assert p.state == ProjectState.ACTIVE
    assert actions == ["start_provisioning", "provisioned"]
    assert provider.audit_log[0]["action"] == "provision"


def test_reconcile_scales_active_project():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    reconcile(p, provider)
    p.desired_compute_units = 4
    assert reconcile(p, provider) == ["start_scaling"]
    assert p.state == ProjectState.SCALING
    assert reconcile(p, provider) == ["scaled"]
    assert p.state == ProjectState.ACTIVE
    assert p.compute_units == 4


def test_reconcile_deletes_project():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    reconcile(p, provider)
    p.state = ProjectState.DELETING
    assert reconcile(p, provider) == ["deleted"]
    assert p.state == ProjectState.DELETED
    assert p.name not in provider.provisioned


def test_provision_failure_retries_then_fails():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    provider.fail_next = True
    actions = reconcile(p, provider)
    assert p.state == ProjectState.PROVISIONING
    assert actions == ["start_provisioning", "provision_failed_retry_pending"]
    # Fail again on each retry until the limit is hit.
    for _ in range(MAX_RETRIES - 1):
        provider.fail_next = True
        reconcile(p, provider)
    assert p.state == ProjectState.FAILED
    assert p.reconcile_attempts == MAX_RETRIES


def test_scale_failure_keeps_project_active():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    reconcile(p, provider)
    p.desired_compute_units = 3
    reconcile(p, provider)
    provider.fail_next = True
    actions = reconcile(p, provider)
    assert p.state == ProjectState.ACTIVE
    assert p.compute_units == 1
    assert actions == ["scale_failed_kept_active"]


def test_scale_below_one_rejected():
    p = make_project()
    provider = SimulatedProvider(CloudProvider.AWS)
    with pytest.raises(ProviderError):
        provider.scale(p, 0)


def test_reconcile_all_covers_three_clouds():
    projects = [
        make_project("a", CloudProvider.AWS),
        make_project("g", CloudProvider.GCP),
        make_project("z", CloudProvider.AZURE),
    ]
    providers = {c: SimulatedProvider(c) for c in CloudProvider}
    results = reconcile_all(projects, providers)
    assert all(p.state == ProjectState.ACTIVE for p in projects)
    assert set(results) == {"a", "g", "z"}
    assert len(providers[CloudProvider.AZURE].audit_log) == 1
