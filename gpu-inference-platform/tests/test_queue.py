from inference_platform.queue import InferenceRequest, RequestQueue


def req(rid, tenant, priority=5, arrived=0.0, max_wait=300.0):
    return InferenceRequest(rid, tenant, "llama-8b", 16.0,
                            priority=priority, arrived_at=arrived,
                            max_wait_seconds=max_wait)


def test_priority_order():
    q = RequestQueue()
    q.enqueue(req("low", "acme", priority=9, arrived=0.0))
    q.enqueue(req("high", "acme", priority=1, arrived=1.0))
    assert q.dequeue().request_id == "high"
    assert q.dequeue().request_id == "low"


def test_fifo_within_priority():
    q = RequestQueue()
    q.enqueue(req("first", "acme", arrived=0.0))
    q.enqueue(req("second", "acme", arrived=1.0))
    assert q.dequeue().request_id == "first"


def test_round_robin_across_tenants():
    q = RequestQueue()
    q.enqueue(req("a1", "acme", arrived=0.0))
    q.enqueue(req("a2", "acme", arrived=1.0))
    q.enqueue(req("b1", "globex", arrived=2.0))
    assert q.dequeue().request_id == "a1"
    # Same priority: globex goes next, not acme's second request.
    assert q.dequeue().request_id == "b1"
    assert q.dequeue().request_id == "a2"


def test_empty_dequeue_returns_none():
    assert RequestQueue().dequeue() is None


def test_drop_stale():
    q = RequestQueue()
    q.enqueue(req("fresh", "acme", arrived=100.0, max_wait=300.0))
    q.enqueue(req("stale", "acme", arrived=0.0, max_wait=300.0))
    dropped = q.drop_stale(now=400.0)
    assert [r.request_id for r in dropped] == ["stale"]
    assert len(q) == 1
    assert q.dropped_stale == 1


def test_depth_by_tenant():
    q = RequestQueue()
    q.enqueue(req("a1", "acme"))
    q.enqueue(req("a2", "acme"))
    q.enqueue(req("b1", "globex"))
    assert q.depth_by_tenant() == {"acme": 2, "globex": 1}
    assert q.depth() == 3
