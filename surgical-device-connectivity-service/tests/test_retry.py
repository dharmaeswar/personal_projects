import pytest

from connectivity.retry import FailoverClient, RetryExhausted, retry_call


def test_retry_succeeds_after_transient_failures():
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ConnectionError("network down")
        return "ok"

    assert retry_call(flaky, attempts=3, base_delay=0,
                      sleep=lambda s: None) == "ok"
    assert attempts["n"] == 3


def test_retry_gives_up_and_reraises():
    def always_down():
        raise ConnectionError("network down")

    with pytest.raises(ConnectionError):
        retry_call(always_down, attempts=2, base_delay=0,
                   sleep=lambda s: None)


def test_retry_does_not_retry_programming_errors():
    def bad():
        raise ValueError("bad input")

    with pytest.raises(ValueError):
        retry_call(bad, attempts=3, base_delay=0, sleep=lambda s: None)


class _Endpoint:
    def __init__(self, fail_times):
        self.fail_times = fail_times
        self.calls = 0

    def fetch(self):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("down")
        return "from-endpoint"


def test_failover_moves_to_next_endpoint():
    primary = _Endpoint(fail_times=10)
    secondary = _Endpoint(fail_times=0)
    client = FailoverClient([primary, secondary], attempts_per_endpoint=1)
    assert client.call("fetch") == "from-endpoint"
    assert client.last_endpoint_used == 1


def test_failover_exhausts_all_endpoints():
    client = FailoverClient([_Endpoint(10), _Endpoint(10)],
                            attempts_per_endpoint=1)
    with pytest.raises(RetryExhausted):
        client.call("fetch")
