"""Tests for token management: pre-request estimation, post-response
logging, and per-business-unit cost attribution (Verizon AI Gateway)."""
import pytest

from gateway.metering import Meter, TokenManager, UsageRecord, estimate_tokens


def test_estimate_tokens_four_chars_per_token():
    assert estimate_tokens("") == 0
    assert estimate_tokens("hi") == 1
    assert estimate_tokens("x" * 8) == 2
    assert estimate_tokens("x" * 9) == 3


def _manager():
    meter = Meter()
    meter.record(UsageRecord("k1", "llama-4-scout", "2026-12-05", 1000, 500, 120.0,
                             business_unit="consumer"))
    meter.record(UsageRecord("k2", "llama-4-scout", "2026-12-05", 2000, 0, 90.0,
                             business_unit="business"))
    meter.record(UsageRecord("k3", "qwen3-32b", "2026-12-05", 400, 100, 80.0))
    return TokenManager(meter)


def test_pre_request_returns_estimate_and_budget_check():
    manager = _manager()
    estimated, within = manager.pre_request(
        "r1", "k1", "llama-4-scout", "x" * 40, "2026-12-05",
        business_unit="consumer", token_budget=20)
    assert estimated == 10
    assert within is True
    estimated, within = manager.pre_request(
        "r2", "k1", "llama-4-scout", "x" * 400, "2026-12-05", token_budget=20)
    assert estimated == 100
    assert within is False


def test_pre_request_duplicate_id_rejected():
    manager = _manager()
    manager.pre_request("r1", "k1", "llama-4-scout", "hello", "2026-12-05")
    with pytest.raises(ValueError):
        manager.pre_request("r1", "k1", "llama-4-scout", "hello", "2026-12-05")


def test_post_response_logs_real_counts_and_clears_pending():
    manager = TokenManager(Meter())
    manager.pre_request("r1", "k9", "llama-4-scout", "x" * 40, "2026-12-05",
                        business_unit="gn&t")
    estimated = manager.post_response("r1", "y" * 80, 110.0)
    assert estimated == 10
    usage = manager._meter.aggregate("k9")
    assert usage["llama-4-scout"]["prompt_tokens"] == 10
    assert usage["llama-4-scout"]["completion_tokens"] == 20
    with pytest.raises(ValueError):
        manager.post_response("r1", "again", 10.0)


def test_post_response_unknown_id_rejected():
    manager = _manager()
    with pytest.raises(ValueError):
        manager.post_response("nope", "text", 10.0)


def test_attribute_by_bu_splits_cost():
    attribution = _manager().attribute_by_bu()
    assert attribution["consumer"]["requests"] == 1
    assert attribution["consumer"]["prompt_tokens"] == 1000
    assert attribution["business"]["requests"] == 1
    # Untagged records are not dropped: they roll up as "unattributed".
    assert attribution["unattributed"]["requests"] == 1
    assert attribution["unattributed"]["prompt_tokens"] == 400
    # llama-4-scout 1000 prompt + 500 completion = 0.00035 + 0.0007
    assert attribution["consumer"]["cost_usd"] == pytest.approx(0.00105, abs=1e-6)


def test_attribute_by_bu_filters_by_day():
    assert _manager().attribute_by_bu(day="2026-12-04") == {}
    assert len(_manager().attribute_by_bu(day="2026-12-05")) == 3
