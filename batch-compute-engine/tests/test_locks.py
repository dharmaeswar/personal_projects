"""Leases with fencing tokens and per-tenant token-bucket throttling."""
from batch_engine.locks import LockManager, TenantThrottles, TokenBucket


def test_lock_acquire_release_reacquire():
    locks = LockManager()
    token = locks.acquire("job-1", "engine-a", ttl_ticks=5, now_tick=0)
    assert token is not None
    assert locks.acquire("job-1", "engine-b", ttl_ticks=5, now_tick=0) is None
    assert locks.release("job-1", token) is True
    assert locks.acquire("job-1", "engine-b", ttl_ticks=5, now_tick=1) is not None


def test_stale_token_cannot_release():
    locks = LockManager()
    token = locks.acquire("job-1", "engine-a", ttl_ticks=5, now_tick=0)
    assert locks.release("job-1", "wrong-token") is False
    assert locks.holder("job-1", now_tick=1) == "engine-a"
    assert locks.release("job-1", token) is True


def test_expired_lease_can_be_taken_over():
    locks = LockManager()
    locks.acquire("job-1", "engine-a", ttl_ticks=2, now_tick=0)
    token_b = locks.acquire("job-1", "engine-b", ttl_ticks=5, now_tick=3)
    assert token_b is not None
    assert locks.holder("job-1", now_tick=3) == "engine-b"


def test_renew_requires_current_token_and_live_lease():
    locks = LockManager()
    token = locks.acquire("job-1", "engine-a", ttl_ticks=2, now_tick=0)
    assert locks.renew("job-1", token, ttl_ticks=5, now_tick=1) is True
    assert locks.acquire("job-1", "engine-b", ttl_ticks=5, now_tick=4) is None
    assert locks.renew("job-1", "stale", ttl_ticks=5, now_tick=4) is False


def test_token_bucket_burst_then_refill():
    bucket = TokenBucket(rate_per_tick=1.0, burst=2)
    assert bucket.allow(0) is True
    assert bucket.allow(0) is True
    assert bucket.allow(0) is False  # burst spent
    assert bucket.allow(2) is True  # 2 ticks refilled 2 tokens
    assert bucket.allow(2) is True
    assert bucket.allow(2) is False


def test_tenant_throttles_are_independent():
    throttles = TenantThrottles(rate_per_tick=0.0, burst=1)
    assert throttles.allow("a", 0) is True
    assert throttles.allow("a", 0) is False  # tenant a spent its burst
    assert throttles.allow("b", 0) is True  # tenant b unaffected
