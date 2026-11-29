"""Reconciler: drives each project toward its desired state.

The reconciler is the heart of a control plane. On every pass it
looks at a project's current state and desired state and takes one
step: start provisioning a draft, finish provisioning, apply a
pending scale, or finish a deletion. Provider failures move the
project to FAILED with a retry count; a failed project retries
provisioning on the next pass, up to a limit, after which it stays
failed for a human to look at instead of looping forever.
"""
from __future__ import annotations

from .lifecycle import transition
from .models import Project, ProjectState
from .providers import ProviderError, SimulatedProvider

MAX_RETRIES = 3


def reconcile(
    project: Project, provider: SimulatedProvider
) -> list:
    """Take one reconciliation step. Returns the actions performed."""
    actions = []
    if project.state == ProjectState.DRAFT:
        transition(project, ProjectState.PROVISIONING)
        actions.append("start_provisioning")
    if project.state == ProjectState.PROVISIONING:
        try:
            provider.provision(project)
            transition(project, ProjectState.ACTIVE)
            actions.append("provisioned")
        except ProviderError as exc:
            project.record(str(exc))
            project.reconcile_attempts += 1
            if project.reconcile_attempts >= MAX_RETRIES:
                transition(project, ProjectState.FAILED)
                actions.append("failed_after_retries")
            else:
                actions.append("provision_failed_retry_pending")
        return actions
    if project.state == ProjectState.ACTIVE:
        if project.desired_compute_units != project.compute_units:
            transition(project, ProjectState.SCALING)
            actions.append("start_scaling")
        return actions
    if project.state == ProjectState.SCALING:
        try:
            provider.scale(project, project.desired_compute_units)
            project.compute_units = project.desired_compute_units
            transition(project, ProjectState.ACTIVE)
            actions.append("scaled")
        except ProviderError as exc:
            project.record(str(exc))
            project.reconcile_attempts += 1
            if project.reconcile_attempts >= MAX_RETRIES:
                transition(project, ProjectState.FAILED)
                actions.append("failed_after_retries")
            else:
                transition(project, ProjectState.ACTIVE)
                actions.append("scale_failed_kept_active")
        return actions
    if project.state == ProjectState.FAILED:
        if project.reconcile_attempts < MAX_RETRIES:
            transition(project, ProjectState.PROVISIONING)
            actions.append("retry_provisioning")
        return actions
    if project.state == ProjectState.DELETING:
        try:
            provider.deprovision(project)
            transition(project, ProjectState.DELETED)
            actions.append("deleted")
        except ProviderError as exc:
            project.record(str(exc))
            actions.append("delete_failed_retry_pending")
        return actions
    return actions


def reconcile_all(
    projects: list, providers: dict
) -> dict:
    """One reconcile pass over every project. Returns actions per project."""
    return {
        p.name: reconcile(p, providers[p.provider]) for p in projects
    }
