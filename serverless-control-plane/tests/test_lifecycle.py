"""Tests for the project lifecycle state machine."""
import pytest

from control_plane.lifecycle import can_transition, transition
from control_plane.models import CloudProvider, Project, ProjectState


def make_project():
    return Project(name="demo", provider=CloudProvider.AWS, region="us-east-1")


def test_draft_can_start_provisioning():
    p = make_project()
    assert can_transition(p, ProjectState.PROVISIONING)
    transition(p, ProjectState.PROVISIONING)
    assert p.state == ProjectState.PROVISIONING
    assert p.events == ["state -> provisioning"]


def test_illegal_transition_rejected():
    p = make_project()
    assert not can_transition(p, ProjectState.ACTIVE)
    with pytest.raises(ValueError, match="illegal transition"):
        transition(p, ProjectState.ACTIVE)
    assert p.state == ProjectState.DRAFT


def test_deleted_is_terminal():
    p = make_project()
    p.state = ProjectState.DELETED
    assert not can_transition(p, ProjectState.ACTIVE)
    with pytest.raises(ValueError):
        transition(p, ProjectState.ACTIVE)


def test_suspend_and_resume():
    p = make_project()
    p.state = ProjectState.ACTIVE
    transition(p, ProjectState.SUSPENDED)
    transition(p, ProjectState.ACTIVE)
    assert p.state == ProjectState.ACTIVE


def test_failed_can_retry_or_delete():
    p = make_project()
    p.state = ProjectState.FAILED
    assert can_transition(p, ProjectState.PROVISIONING)
    assert can_transition(p, ProjectState.DELETING)
    assert not can_transition(p, ProjectState.ACTIVE)
