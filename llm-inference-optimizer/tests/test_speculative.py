"""Tests for speculative decoding (added Dec 6, 2026, Zoom AI Engineer)."""

import pytest

from inference_optimizer.speculative import (
    SpeculativeConfig,
    acceptance_gate,
    compare_lookaheads,
    expected_tokens_per_pass,
    simulate_speculative,
)


def test_accept_prob_one_accepts_everything():
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=1.0)
    result = simulate_speculative(100, config, seed=3)
    assert result.target_tokens >= 100
    assert result.acceptance_rate == 1.0
    # Every step yields lookahead + 1 tokens (4 proposals + 1 bonus).
    assert result.tokens_per_target_pass == 5.0


def test_accept_prob_zero_is_baseline():
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=0.0)
    result = simulate_speculative(50, config, seed=3)
    assert result.accepted_tokens == 0
    assert result.tokens_per_target_pass == 1.0


def test_every_step_makes_progress():
    config = SpeculativeConfig(draft_lookahead=2, accept_prob=0.3)
    result = simulate_speculative(37, config, seed=11)
    assert result.target_tokens >= 37
    assert result.target_passes <= 37


def test_simulation_matches_closed_form():
    # With many tokens the measured tokens/pass converges on the
    # geometric expectation (1 - p**(k+1)) / (1 - p).
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=0.8)
    result = simulate_speculative(20000, config, seed=5)
    expected = expected_tokens_per_pass(4, 0.8)
    assert abs(result.tokens_per_target_pass - expected) < 0.05


def test_expected_tokens_per_pass_values():
    assert expected_tokens_per_pass(4, 1.0) == 5.0
    assert expected_tokens_per_pass(4, 0.0) == 1.0
    # k=1, p=0.5: 1 + 0.5 = 1.5 tokens per pass.
    assert expected_tokens_per_pass(1, 0.5) == pytest.approx(1.5)
    # k=4, p=0.8: 1 + .8 + .64 + .512 + .4096 = 3.3616.
    assert expected_tokens_per_pass(4, 0.8) == pytest.approx(3.3616)


def test_expected_tokens_per_pass_rejects_bad_inputs():
    with pytest.raises(ValueError):
        expected_tokens_per_pass(0, 0.8)
    with pytest.raises(ValueError):
        expected_tokens_per_pass(4, 1.5)


def test_config_rejects_bad_inputs():
    with pytest.raises(ValueError):
        SpeculativeConfig(draft_lookahead=0, accept_prob=0.8)
    with pytest.raises(ValueError):
        SpeculativeConfig(draft_lookahead=4, accept_prob=-0.1)


def test_simulate_rejects_non_positive_tokens():
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=0.8)
    with pytest.raises(ValueError):
        simulate_speculative(0, config)


def test_same_seed_is_reproducible():
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=0.7)
    first = simulate_speculative(500, config, seed=9)
    second = simulate_speculative(500, config, seed=9)
    assert first.target_passes == second.target_passes
    assert first.accepted_tokens == second.accepted_tokens


def test_compare_lookaheads_ranks_best_first():
    ranked = compare_lookaheads(5000, 0.8, [1, 2, 4, 8], seed=5)
    assert len(ranked) == 4
    speeds = [r.tokens_per_target_pass for r in ranked]
    assert speeds == sorted(speeds, reverse=True)
    # k=8 beats k=1 at p=0.8: more lookahead, still mostly accepted.
    assert ranked[0].config.draft_lookahead == 8
    assert ranked[-1].config.draft_lookahead == 1


def test_acceptance_gate():
    config = SpeculativeConfig(draft_lookahead=4, accept_prob=0.9)
    result = simulate_speculative(1000, config, seed=2)
    assert acceptance_gate(result, 1.0)
    assert acceptance_gate(result, 2.0)
    # A 4x bar is above the closed-form expectation at p=0.9 (4.0951
    # is the max; measured must clear it, so this fails honestly).
    assert not acceptance_gate(result, 5.0)
    with pytest.raises(ValueError):
        acceptance_gate(result, 0.5)


def test_low_acceptance_gives_little_speedup():
    config = SpeculativeConfig(draft_lookahead=8, accept_prob=0.2)
    result = simulate_speculative(5000, config, seed=4)
    # Closed form: (1 - 0.2**9) / 0.8 = 1.25 tokens per pass.
    assert result.tokens_per_target_pass == pytest.approx(1.25, abs=0.05)
