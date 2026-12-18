"""Tests for the generative-model arena (OpenArt GTM update)."""
import pytest

from agent_engine.arena import (
    Arena, GenModel, SEEDED_MODELS, demo, rank_prototypes,
    trend_to_prototype_score,
)


def test_arena_needs_two_models():
    with pytest.raises(ValueError):
        Arena([SEEDED_MODELS[0]])


def test_round_robin_only_within_modality():
    arena = Arena(SEEDED_MODELS, seed=7)
    battles = arena.run_round_robin(["portrait"], rounds=2)
    # 3 image models -> 3 pairs, 2 video models -> 1 pair; x2 rounds.
    assert len(battles) == 8
    for b in battles:
        assert (arena.models[b.model_a].modality
                == arena.models[b.model_b].modality)


def test_elo_is_zero_sum_and_moves_to_winner():
    strong = GenModel("strong", "image", {"portrait": 0.95}, 2.0, 0.0)
    weak = GenModel("weak", "image", {"portrait": 0.40}, 2.0, 0.0)
    arena = Arena([strong, weak], seed=1)
    for _ in range(30):
        arena.battle("strong", "weak", "portrait")
    assert arena.elo["strong"] > 1500 > arena.elo["weak"]
    assert abs(arena.elo["strong"] + arena.elo["weak"] - 3000) < 1e-6


def test_always_failing_model_never_wins():
    ok = GenModel("ok", "image", {"portrait": 0.7}, 2.0, 0.0)
    broken = GenModel("broken", "image", {"portrait": 0.99}, 2.0, 1.0)
    arena = Arena([ok, broken], seed=3)
    for _ in range(10):
        assert arena.battle("ok", "broken", "portrait").winner == "ok"
    report = {r.name: r for r in arena.leaderboard()}
    assert report["broken"].failure_rate == 1.0
    assert report["broken"].wins == 0


def test_leaderboard_sorted_by_elo_with_rates():
    reports = demo()
    assert [r.elo for r in reports] == sorted(
        (r.elo for r in reports), reverse=True)
    for r in reports:
        assert 0.0 <= r.win_rate <= 1.0
        assert r.battles > 0
        assert r.mean_latency_s > 0


def test_best_for_category_is_reliability_adjusted():
    arena = Arena(SEEDED_MODELS)
    # anime: img-gamma 0.88 quality beats img-beta 0.80 despite failures.
    assert arena.best_for_category("anime", "image") == "img-gamma"
    assert arena.best_for_category("anime", "audio") is None


def test_trend_to_prototype_ranking():
    ranked = rank_prototypes([
        {"name": "slow-big", "demand_growth": 0.5, "quality_gap": 0.4,
         "build_weeks": 9},
        {"name": "fast-hot", "demand_growth": 0.45, "quality_gap": 0.35,
         "build_weeks": 3},
    ])
    assert ranked[0]["name"] == "fast-hot"
    with pytest.raises(ValueError):
        trend_to_prototype_score(0.1, 0.1, 0)


def test_demo_is_deterministic():
    first = [(r.name, r.elo, r.wins) for r in demo()]
    second = [(r.name, r.elo, r.wins) for r in demo()]
    assert first == second
