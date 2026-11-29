"""Project lifecycle state machine.

Legal transitions mirror a real control plane: a project is created
(DRAFT), provisioned (PROVISIONING -> ACTIVE), scaled while active,
suspended and resumed, and finally deleted. Illegal transitions are
rejected so the reconciler can never drive a project into a state the
platform cannot serve.
"""
from __future__ import annotations

from .models import Project, ProjectState

_ALLOWED = {
    ProjectState.DRAFT: {ProjectState.PROVISIONING, ProjectState.DELETING},
    ProjectState.PROVISIONING: {ProjectState.ACTIVE, ProjectState.FAILED},
    ProjectState.ACTIVE: {
        ProjectState.SCALING,
        ProjectState.SUSPENDED,
        ProjectState.DELETING,
        ProjectState.FAILED,
    },
    ProjectState.SCALING: {ProjectState.ACTIVE, ProjectState.FAILED},
    ProjectState.SUSPENDED: {ProjectState.ACTIVE, ProjectState.DELETING},
    ProjectState.FAILED: {ProjectState.PROVISIONING, ProjectState.DELETING},
    ProjectState.DELETING: {ProjectState.DELETED},
    ProjectState.DELETED: set(),
}


def can_transition(project: Project, target: ProjectState) -> bool:
    return target in _ALLOWED[project.state]


def transition(project: Project, target: ProjectState) -> Project:
    """Move a project to a new state, or raise on an illegal move."""
    if not can_transition(project, target):
        raise ValueError(
            f"illegal transition {project.state.value} -> {target.value} "
            f"for project {project.name!r}"
        )
    project.state = target
    project.record(f"state -> {target.value}")
    return project
