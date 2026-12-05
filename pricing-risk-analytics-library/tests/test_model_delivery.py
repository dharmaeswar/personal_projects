"""Tests for the research-to-production model delivery pipeline."""

import pytest

from pricing_lib.black_scholes import bs_greeks, bs_price
from pricing_lib.model_delivery import (
    DeliveryPipeline,
    ModelCandidate,
    bs_candidate,
    greeks_gate,
    monitor,
    reprice_gate,
    stability_gate,
)
from pricing_lib.pde import crank_nicolson_price

CASES = [
    (100.0, 100.0, 1.0, 0.05, 0.20, "call"),
    (100.0, 95.0, 0.5, 0.05, 0.25, "put"),
    (100.0, 110.0, 2.0, 0.04, 0.22, "call"),
]


def _fd_greeks(price_fn, S, K, T, r, sigma, option="call"):
    """Central-difference delta/gamma from any pricing callable."""
    h = 0.5
    up = price_fn(S + h, K, T, r, sigma, option)
    dn = price_fn(S - h, K, T, r, sigma, option)
    mid = price_fn(S, K, T, r, sigma, option)
    return {"delta": (up - dn) / (2 * h), "gamma": (up - 2 * mid + dn) / (h * h)}


def _pde_candidate():
    return ModelCandidate(
        "cn-pde-call",
        "0.2.0",
        "quant-dev",
        lambda S, K, T, r, sigma, option="call": crank_nicolson_price(
            S, K, T, r, sigma, option
        ),
        lambda S, K, T, r, sigma, option="call": _fd_greeks(
            crank_nicolson_price, S, K, T, r, sigma, option
        ),
    )


def test_reprice_gate_passes_for_pde_candidate():
    gate = reprice_gate(_pde_candidate(), CASES, tolerance=0.10)
    assert gate.passed, gate.detail


def test_reprice_gate_fails_for_biased_candidate():
    bad = ModelCandidate(
        "biased", "0.1.0", "quant-dev",
        lambda S, K, T, r, sigma, option="call": 1.5 * bs_price(S, K, T, r, sigma, option),
        bs_greeks,
    )
    gate = reprice_gate(bad, CASES, tolerance=0.05)
    assert not gate.passed
    assert "worst repricing error" in gate.detail


def test_greeks_gate_passes_for_bs_call():
    gate = greeks_gate(bs_candidate("bs", "1.0.0", "quant-dev"), 100.0, 100.0, 1.0, 0.05, 0.20)
    assert gate.passed, gate.detail


def test_greeks_gate_fails_for_impossible_delta():
    bad = ModelCandidate(
        "bad-delta", "0.1.0", "quant-dev", bs_price,
        lambda S, K, T, r, sigma, option="call": {"delta": 1.4, "gamma": 0.01},
    )
    assert not greeks_gate(bad, 100.0, 100.0, 1.0, 0.05, 0.20).passed


def test_stability_gate_passes_for_pde_candidate():
    gate = stability_gate(_pde_candidate(), [80.0, 90.0, 100.0, 110.0, 120.0],
                          100.0, 1.0, 0.05, 0.20)
    assert gate.passed, gate.detail


def test_stability_gate_fails_when_price_falls_with_spot():
    bad = ModelCandidate(
        "falling", "0.1.0", "quant-dev",
        lambda S, K, T, r, sigma, option="call": 200.0 - S,
        bs_greeks,
    )
    gate = stability_gate(bad, [80.0, 90.0, 100.0], 100.0, 1.0, 0.05, 0.20)
    assert not gate.passed
    assert "price fell" in gate.detail


def test_pipeline_promotes_through_all_stages():
    pipe = DeliveryPipeline(bs_candidate("bs", "1.0.0", "quant-dev"))
    gates = [reprice_gate(pipe.candidate, CASES),
             greeks_gate(pipe.candidate, 100.0, 100.0, 1.0, 0.05, 0.20)]
    for expected in ("validation", "sandbox", "production"):
        assert pipe.advance(gates) is True
        assert pipe.stage == expected
    assert len(pipe.audit) == 4  # registration + 3 promotions


def test_pipeline_blocks_on_failed_gate_and_records_it():
    pipe = DeliveryPipeline(bs_candidate("bs", "1.0.0", "quant-dev"))
    bad_gate = reprice_gate(
        ModelCandidate("biased", "0.1.0", "x",
                       lambda *a: 99.0, bs_greeks),
        CASES, tolerance=0.05)
    assert pipe.advance([bad_gate]) is False
    assert pipe.stage == "research"
    assert pipe.audit[-1].decision == "blocked"
    assert "reprice" in pipe.audit[-1].reason


def test_pipeline_refuses_to_advance_past_production():
    pipe = DeliveryPipeline(bs_candidate("bs", "1.0.0", "quant-dev"))
    gates = [reprice_gate(pipe.candidate, CASES)]
    for _ in range(3):
        pipe.advance(gates)
    assert pipe.stage == "production"
    assert pipe.advance(gates) is False


def test_monitor_flags_drift_beyond_threshold():
    result = monitor([10.0, 10.5, 11.0], [10.0, 10.9, 11.0], threshold=0.05)
    assert result["flagged"] is True
    assert result["breaches"] == 1


def test_monitor_passes_when_live_matches_baseline():
    result = monitor([10.0, 10.5, 11.0], [10.01, 10.49, 11.0], threshold=0.05)
    assert result["flagged"] is False
    assert result["breaches"] == 0


def test_monitor_rejects_mismatched_series():
    with pytest.raises(ValueError):
        monitor([10.0], [10.0, 10.5])
