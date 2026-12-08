import pytest

from ai_platform.queue import JobQueue


def _double(payload):
    return payload["value"] * 2


def test_submit_and_process_succeeds():
    queue = JobQueue()
    queue.register("double", _double)
    job_id = queue.submit("double", {"value": 21})
    queue.process_all()
    job = queue.get(job_id)
    assert job["status"] == "succeeded"
    assert job["result"] == 42
    assert job["attempts"] == 1


def test_submit_unknown_job_raises():
    queue = JobQueue()
    with pytest.raises(ValueError):
        queue.submit("missing", {})


def test_failing_job_retries_then_dead_letters():
    calls = {"n": 0}

    def flaky(payload):
        calls["n"] += 1
        raise RuntimeError("boom")

    queue = JobQueue(max_retries=3)
    queue.register("flaky", flaky)
    job_id = queue.submit("flaky", {})
    queue.process_all()
    assert queue.get(job_id)["status"] == "pending"
    queue.process_all()
    assert queue.get(job_id)["status"] == "pending"
    queue.process_all()
    job = queue.get(job_id)
    assert job["status"] == "failed"
    assert job["attempts"] == 3
    assert job_id in queue.dead_letter
    assert calls["n"] == 3


def test_transient_failure_recovers_on_retry():
    calls = {"n": 0}

    def once_fails(payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first attempt fails")
        return "ok"

    queue = JobQueue(max_retries=3)
    queue.register("once", once_fails)
    job_id = queue.submit("once", {})
    queue.process_all()
    queue.process_all()
    job = queue.get(job_id)
    assert job["status"] == "succeeded"
    assert job["result"] == "ok"
    assert job["attempts"] == 2


def test_next_attempt_in_backs_off_exponentially():
    queue = JobQueue(max_retries=3, backoff_seconds=2.0)
    queue.register("fail", lambda p: (_ for _ in ()).throw(RuntimeError("x")))
    job_id = queue.submit("fail", {})
    queue.process_all()
    assert queue.next_attempt_in(job_id) == 2.0
    queue.process_all()
    assert queue.next_attempt_in(job_id) == 4.0


def test_status_counts():
    queue = JobQueue()
    queue.register("double", _double)
    first = queue.submit("double", {"value": 1})
    second = queue.submit("double", {"value": 2})
    queue.process_all()
    counts = queue.status_counts()
    assert counts["succeeded"] == 2
    assert counts["pending"] == 0
    assert queue.get("job-9999") is None
    assert queue.get(first)["job_id"] == first
    assert queue.get(second)["job_id"] == second
