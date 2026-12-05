"""Tests for long-running orchestration runs: lifecycle, queue, fairness."""
from __future__ import annotations

import pytest

from workflow_platform.runs import (
    CANCELLED,
    FAILED,
    PAUSED,
    QUEUED,
    RUNNING,
    SUCCEEDED,
    OrchestrationRun,
    RunQueue,
    TokenBucket,
)


def _run(run_id="run-1", tenant="acme", key="key-1", steps=3, attempts=3):
    return OrchestrationRun(
        run_id=run_id, tenant=tenant, dag_id="payroll-sync",
        idempotency_key=key, total_steps=steps, max_attempts=attempts,
    )


def test_launch_is_idempotent():
    queue = RunQueue()
    first = queue.launch(_run())
    second = queue.launch(_run(run_id="run-2"))
    assert second is first
    assert queue.queued_count("acme") == 1


def test_full_queue_rejects_new_launch():
    queue = RunQueue(max_queued_per_tenant=1)
    queue.launch(_run())
    with pytest.raises(ValueError, match="queue full"):
        queue.launch(_run(run_id="run-2", key="key-2"))


def test_start_and_complete_steps_checkpoints_progress():
    run = _run()
    run.start()
    assert run.state == RUNNING
    run.complete_step("fetch-payroll", "412 rows")
    run.complete_step("transform", "412 rows mapped")
    assert run.checkpoint.step_index == 2
    assert run.checkpoint.step_outputs["fetch-payroll"] == "412 rows"


def test_pause_and_resume_keeps_checkpoint():
    run = _run()
    run.start()
    run.complete_step("fetch-payroll", "412 rows")
    run.pause()
    assert run.state == PAUSED
    run.resume()
    assert run.state == RUNNING
    assert run.checkpoint.step_index == 1  # no step re-run after resume
    run.complete_step("transform", "done")
    run.complete_step("load", "done")
    run.succeed()
    assert run.state == SUCCEEDED


def test_illegal_transition_raises():
    run = _run()
    with pytest.raises(ValueError, match="cannot move queued -> paused"):
        run.pause()
    run.start()
    run.complete_step("a", "x")
    with pytest.raises(ValueError, match="cannot succeed"):
        run.succeed()


def test_complete_step_while_paused_raises():
    run = _run()
    run.start()
    run.pause()
    with pytest.raises(ValueError, match="while paused"):
        run.complete_step("fetch-payroll", "412 rows")


def test_fail_then_dead_letter_after_attempts_exhausted():
    queue = RunQueue()
    run = _run(attempts=1)
    queue.launch(run)
    run.start()
    run.fail("downstream API timed out")
    assert run.state == FAILED
    assert run.failure_reason == "downstream API timed out"
    queue.dead_letter_run(run)
    assert queue.dead_letter == [run]


def test_dead_letter_rejects_non_failed_run():
    queue = RunQueue()
    run = _run()
    with pytest.raises(ValueError, match="only a failed run"):
        queue.dead_letter_run(run)


def test_retry_allowed_until_attempts_run_out():
    run = _run(attempts=2)
    assert run.retry_allowed() is True
    run.start()
    assert run.retry_allowed() is True
    run.attempts = 2
    assert run.retry_allowed() is False


def test_retry_delays_use_capped_exponential_backoff():
    run = _run(attempts=3)
    assert run.retry_delays() == [60, 120]


def test_token_bucket_blocks_when_empty_and_refills():
    bucket = TokenBucket(capacity=2, refill_per_second=100.0)
    assert bucket.allow() is True
    assert bucket.allow() is True
    assert bucket.allow() is False
    assert bucket.available() > 0  # refilled while the test ran


def test_dispatch_respects_concurrency_and_rate_limit():
    queue = RunQueue()
    queue.launch(_run())
    queue.launch(_run(run_id="run-2", key="key-2"))
    bucket = TokenBucket(capacity=10, refill_per_second=10.0)
    assert queue.dispatch_next("acme", bucket, running=1, max_concurrent=1) is None
    first = queue.dispatch_next("acme", bucket, running=0, max_concurrent=1)
    assert first is not None and first.state == RUNNING
    assert queue.queued_count("acme") == 1


def test_dispatch_empty_bucket_dispatches_nothing():
    queue = RunQueue()
    queue.launch(_run())
    bucket = TokenBucket(capacity=0, refill_per_second=0.0)
    assert queue.dispatch_next("acme", bucket, running=0, max_concurrent=5) is None
    assert queue.queued_count("acme") == 1


def test_tenant_queues_are_isolated():
    queue = RunQueue()
    queue.launch(_run(tenant="acme"))
    queue.launch(_run(run_id="run-2", tenant="globex", key="key-2"))
    assert queue.queued_count("acme") == 1
    assert queue.queued_count("globex") == 1
    assert queue.queued_for("acme")[0].tenant == "acme"


def test_cancel_from_queued_and_running():
    run = _run()
    run.cancel()
    assert run.state == CANCELLED
    other = _run(run_id="run-2", key="key-2")
    other.start()
    other.cancel()
    assert other.state == CANCELLED


def test_full_run_lifecycle_end_to_end():
    queue = RunQueue()
    bucket = TokenBucket(capacity=5, refill_per_second=5.0)
    run = queue.launch(_run(steps=2))
    dispatched = queue.dispatch_next("acme", bucket, running=0, max_concurrent=2)
    assert dispatched is run
    run.complete_step("fetch-payroll", "412 rows")
    run.pause()
    run.resume()
    run.complete_step("load", "412 rows written")
    run.succeed()
    assert run.state == SUCCEEDED
    assert run.checkpoint.completed_steps == ["fetch-payroll", "load"]
