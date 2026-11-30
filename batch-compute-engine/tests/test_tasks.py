"""Task lifecycle state machine."""
import pytest

from batch_engine.tasks import Task, TaskError, TaskState


def test_valid_lifecycle():
    task = Task(tenant="sim", name="job-a", duration_ticks=2)
    assert task.state is TaskState.QUEUED
    task.transition(TaskState.ADMITTED)
    task.transition(TaskState.RUNNING)
    assert task.attempts == 1
    task.transition(TaskState.SUCCEEDED)
    assert task.is_terminal


def test_illegal_transition_raises():
    task = Task(tenant="sim", name="job-a")
    with pytest.raises(TaskError):
        task.transition(TaskState.RUNNING)  # QUEUED -> RUNNING is illegal
    task.transition(TaskState.CANCELLED)
    with pytest.raises(TaskError):
        task.transition(TaskState.QUEUED)  # terminal states are final


def test_failed_task_can_retry():
    task = Task(tenant="sim", name="job-a")
    task.transition(TaskState.ADMITTED)
    task.transition(TaskState.RUNNING)
    task.transition(TaskState.FAILED)
    task.transition(TaskState.QUEUED)
    assert task.state is TaskState.QUEUED


def test_preempted_task_returns_to_queue_with_fresh_ticks():
    task = Task(tenant="sim", name="job-a", duration_ticks=4)
    task.transition(TaskState.ADMITTED)
    task.transition(TaskState.RUNNING)
    task.remaining_ticks = 1
    task.transition(TaskState.QUEUED)
    assert task.remaining_ticks == 4
    assert task.node_id is None


def test_invalid_task_definition():
    with pytest.raises(TaskError):
        Task(tenant="sim", name="bad", cpu=0)
    with pytest.raises(TaskError):
        Task(tenant="sim", name="bad", priority=11)
    with pytest.raises(TaskError):
        Task(tenant="sim", name="bad", duration_ticks=0)
