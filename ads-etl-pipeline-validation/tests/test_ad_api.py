"""Tests for ads_etl.ad_api: contracts, idempotency, rate limiting,
circuit breaker and saga orchestration (Reddit SWE 8460679 update)."""

import threading

import pytest

from ads_etl.ad_api import (
    ApiError,
    CircuitBreaker,
    ContractRegistry,
    EndpointContract,
    IdempotencyStore,
    RateLimiter,
    SagaStep,
    create_campaign_saga,
)


def _create_ad_contract(version):
    return EndpointContract(
        endpoint="POST /ads",
        version=version,
        request={
            "ad_id": (str, True),
            "campaign_id": (str, True),
            "bid": (float, True),
            "ad_format": (str, False),
        },
        response={"ad_id": str, "status": str},
    )


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now


# --- Contracts ---------------------------------------------------------------

def test_register_and_validate_request():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    payload = {"ad_id": "a1", "campaign_id": "c1", "bid": 1.5}
    assert reg.validate_request("POST /ads", "v1", payload) == payload


def test_validate_missing_required_field():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    with pytest.raises(ApiError, match="missing required field: 'bid'"):
        reg.validate_request("POST /ads", "v1", {"ad_id": "a1", "campaign_id": "c1"})


def test_validate_wrong_type():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    payload = {"ad_id": "a1", "campaign_id": "c1", "bid": "1.5"}
    with pytest.raises(ApiError, match="must be float"):
        reg.validate_request("POST /ads", "v1", payload)


def test_validate_unknown_field_rejected():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    payload = {"ad_id": "a1", "campaign_id": "c1", "bid": 1.5, "surprise": True}
    with pytest.raises(ApiError, match="unknown fields: surprise"):
        reg.validate_request("POST /ads", "v1", payload)


def test_validate_unknown_version():
    reg = ContractRegistry()
    with pytest.raises(ApiError, match="no contract"):
        reg.validate_request("POST /ads", "v9", {})


def test_duplicate_registration_rejected():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    with pytest.raises(ApiError, match="already registered"):
        reg.register(_create_ad_contract("v1"))


def test_compat_allows_adding_optional_field():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    v2 = _create_ad_contract("v2")
    v2.request["targeting"] = (dict, False)
    reg.register(v2)
    assert reg.check_compat("POST /ads", "v1", "v2") == ["targeting"]


def test_compat_rejects_removed_required_field():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    v2 = _create_ad_contract("v2")
    del v2.request["bid"]
    reg.register(v2)
    with pytest.raises(ApiError, match="removed in v2"):
        reg.check_compat("POST /ads", "v1", "v2")


def test_compat_rejects_type_change():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    v2 = _create_ad_contract("v2")
    v2.request["bid"] = (int, True)
    reg.register(v2)
    with pytest.raises(ApiError, match="type changed"):
        reg.check_compat("POST /ads", "v1", "v2")


def test_compat_rejects_optional_becoming_required():
    reg = ContractRegistry()
    reg.register(_create_ad_contract("v1"))
    v2 = _create_ad_contract("v2")
    v2.request["ad_format"] = (str, True)
    reg.register(v2)
    with pytest.raises(ApiError, match="became required"):
        reg.check_compat("POST /ads", "v1", "v2")


# --- Idempotency ---------------------------------------------------------------

def test_create_once_returns_stored_result_on_retry():
    store = IdempotencyStore()
    calls = []

    def create(payload):
        calls.append(payload["ad_id"])
        return {"ad_id": payload["ad_id"], "status": "created"}

    payload = {"ad_id": "a1"}
    first = store.create_once("key-1", payload, create)
    second = store.create_once("key-1", payload, create)
    assert first == second == {"ad_id": "a1", "status": "created"}
    assert calls == ["a1"]  # ran once, not twice


def test_create_once_key_conflict_on_different_payload():
    store = IdempotencyStore()
    store.create_once("key-1", {"ad_id": "a1"}, lambda p: {"ad_id": "a1"})
    with pytest.raises(ApiError, match="key conflict"):
        store.create_once("key-1", {"ad_id": "a2"}, lambda p: {"ad_id": "a2"})


def test_create_once_empty_key_rejected():
    store = IdempotencyStore()
    with pytest.raises(ApiError, match="non-empty"):
        store.create_once("", {"ad_id": "a1"}, lambda p: {})


def test_create_once_thread_safe_under_retries():
    store = IdempotencyStore()
    calls = []

    def create(payload):
        calls.append(1)
        return {"ad_id": "a1", "status": "created"}

    def worker():
        store.create_once("key-1", {"ad_id": "a1"}, create)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1


# --- Rate limiting -------------------------------------------------------------

def test_rate_limiter_allows_within_capacity_then_blocks():
    clock = FakeClock()
    limiter = RateLimiter(capacity=3, refill_per_second=1.0, now_fn=clock)
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is False


def test_rate_limiter_refills_over_time():
    clock = FakeClock()
    limiter = RateLimiter(capacity=2, refill_per_second=1.0, now_fn=clock)
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is False
    clock.now += 1.5  # 1.5 tokens refilled
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-a") is False


def test_rate_limiter_is_per_client():
    clock = FakeClock()
    limiter = RateLimiter(capacity=1, refill_per_second=1.0, now_fn=clock)
    assert limiter.allow("client-a") is True
    assert limiter.allow("client-b") is True


def test_rate_limiter_cost_over_capacity_rejected():
    limiter = RateLimiter(capacity=2, refill_per_second=1.0)
    with pytest.raises(ApiError, match="exceeds bucket capacity"):
        limiter.allow("client-a", cost=3)


# --- Circuit breaker -----------------------------------------------------------

def test_circuit_breaker_opens_after_threshold():
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=10.0, now_fn=clock)

    def boom():
        raise RuntimeError("downstream down")

    with pytest.raises(RuntimeError):
        breaker.call(boom)
    with pytest.raises(RuntimeError):
        breaker.call(boom)
    assert breaker.state == "open"
    with pytest.raises(ApiError, match="circuit breaker is open"):
        breaker.call(lambda: "ok")


def test_circuit_breaker_half_open_probe_then_close():
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=5.0, now_fn=clock)
    with pytest.raises(RuntimeError):
        breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert breaker.state == "open"
    clock.now += 6.0
    assert breaker.state == "half-open"
    assert breaker.call(lambda: "ok") == "ok"
    assert breaker.state == "closed"


def test_circuit_breaker_half_open_failure_reopens():
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=1, cooldown_seconds=5.0, now_fn=clock)
    with pytest.raises(RuntimeError):
        breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("down")))
    clock.now += 6.0
    with pytest.raises(RuntimeError):
        breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("still down")))
    assert breaker.state == "open"


def test_circuit_breaker_success_resets_failures():
    breaker = CircuitBreaker(failure_threshold=2)
    with pytest.raises(RuntimeError):
        breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert breaker.call(lambda: "ok") == "ok"
    assert breaker.state == "closed"


# --- Saga ----------------------------------------------------------------------

def test_saga_commits_when_all_steps_succeed():
    log = []

    def step(name):
        return SagaStep(
            service=name,
            run=lambda: log.append(f"run:{name}"),
            compensate=lambda: log.append(f"undo:{name}"),
        )

    result = create_campaign_saga([step("ads"), step("budget"), step("targeting")])
    assert result == {"status": "committed", "steps": ["ads", "budget", "targeting"]}
    assert log == ["run:ads", "run:budget", "run:targeting"]


def test_saga_compensates_in_reverse_on_failure():
    log = []

    def ok_step(name):
        return SagaStep(
            service=name,
            run=lambda: log.append(f"run:{name}"),
            compensate=lambda: log.append(f"undo:{name}"),
        )

    def failing_step():
        def run():
            raise RuntimeError("budget service rejected")

        return SagaStep(service="budget", run=run, compensate=lambda: log.append("undo:budget"))

    result = create_campaign_saga([ok_step("ads"), failing_step(), ok_step("targeting")])
    assert result["status"] == "compensated"
    assert result["failed_step"] == "budget"
    assert result["compensated"] == ["ads"]
    assert "run:targeting" not in log  # later steps never ran


def test_saga_records_compensation_failure():
    def ok_step(name, fail_undo=False):
        def compensate():
            if fail_undo:
                raise RuntimeError("undo failed")

        return SagaStep(service=name, run=lambda: None, compensate=compensate)

    def failing_step():
        def run():
            raise RuntimeError("targeting rejected")

        return SagaStep(service="targeting", run=run, compensate=lambda: None)

    result = create_campaign_saga([ok_step("ads", fail_undo=True), failing_step()])
    assert result["status"] == "compensated"
    assert result["compensation_failures"] == ["ads"]


def test_saga_empty_steps_rejected():
    with pytest.raises(ApiError, match="at least one step"):
        create_campaign_saga([])
