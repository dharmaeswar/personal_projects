import time

import pytest

from edgeprimitives import MessageQueue, Metrics, TaskWorker
from edgeprimitives.monitoring import AlertRule


@pytest.fixture
def queue():
    q = MessageQueue(max_attempts=3)
    yield q
    q.close()


def test_worker_processes_batch_and_acks(queue):
    queue.enqueue_many([{"n": 1}, {"n": 2}, {"n": 3}])
    seen = []
    worker = TaskWorker(queue)
    summary = worker.run_once(lambda body: seen.append(body["n"]))
    assert seen == [1, 2, 3]
    assert summary["processed"] == 3
    assert summary["queue_depth"] == 0
    assert summary["metrics"]["process_task"]["total"] == 3
    assert summary["metrics"]["process_task"]["errors"] == 0


def test_worker_failure_nacks_and_continues_batch(queue):
    queue.enqueue_many([{"n": 1}, {"n": 2}])

    def handler(body):
        if body["n"] == 1:
            raise ValueError("bad record")

    worker = TaskWorker(queue)
    summary = worker.run_once(handler)
    assert summary["processed"] == 1
    assert summary["failed"] == 1
    assert summary["queue_depth"] == 1  # failed message retried, not lost
    assert summary["metrics"]["process_task"]["errors"] == 1


def test_worker_dead_letters_after_max_attempts(queue):
    queue.enqueue({"n": 1})
    worker = TaskWorker(queue)

    def handler(body):
        raise RuntimeError("always fails")

    worker.run_until_empty(handler)
    assert worker.dead_lettered == 1
    assert queue.depth() == 0
    assert queue.dead_letter_count() == 1
    assert queue.dead_letters()[0]["reason"].startswith("RuntimeError")


def test_worker_alerts_fire_on_queue_depth(queue):
    queue.enqueue_many([{"n": i} for i in range(5)])
    worker = TaskWorker(
        queue, alert_rules=[AlertRule("queue-backlog", "queue.depth", 2.0)]
    )
    assert worker.alerts()  # depth 5 > threshold 2
    worker.run_until_empty(lambda body: None)
    assert worker.alerts() == []  # drained, no alert


def test_retry_backoff_hides_message_then_releases_it():
    q = MessageQueue(max_attempts=3, retry_base_s=0.05, retry_max_s=1.0)
    try:
        mid = q.enqueue({"n": 1})
        q.lease()
        assert q.nack(mid, "boom") == "retried"
        assert q.lease() == []  # hidden behind the backoff delay
        time.sleep(0.12)  # first backoff is 0.05s (base * 2**0)
        leased = q.lease()
        assert [m["id"] for m in leased] == [mid]
    finally:
        q.close()


def test_retry_backoff_doubles_each_attempt():
    q = MessageQueue(max_attempts=4, retry_base_s=0.05, retry_max_s=1.0)
    try:
        mid = q.enqueue({"n": 1})
        q.lease()
        q.nack(mid, "boom")  # delay 0.05s
        time.sleep(0.12)
        q.lease()
        q.nack(mid, "boom")  # delay 0.10s (base * 2**1)
        assert q.lease() == []  # still hidden after only a moment
        time.sleep(0.12)
        assert [m["id"] for m in q.lease()] == [mid]
    finally:
        q.close()


def test_backoff_capped_at_max():
    q = MessageQueue(max_attempts=5, retry_base_s=10.0, retry_max_s=0.05)
    try:
        mid = q.enqueue({"n": 1})
        q.lease()
        q.nack(mid, "boom")  # would be 10s, capped at 0.05s
        time.sleep(0.12)
        assert [m["id"] for m in q.lease()] == [mid]
    finally:
        q.close()
