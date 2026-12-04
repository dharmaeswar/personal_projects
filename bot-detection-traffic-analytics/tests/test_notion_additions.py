"""Tests for the AI-agent-workflow abuse detection (Notion addition)."""
import pytest

from botdetect import ai_misuse


@pytest.fixture(scope="module")
def sessions():
    return ai_misuse.generate_ai_sessions()


def test_generate_ai_sessions_is_deterministic():
    assert ai_misuse.generate_ai_sessions() == ai_misuse.generate_ai_sessions()
    assert len(ai_misuse.generate_ai_sessions()) == 600


def test_generate_ai_sessions_segments(sessions):
    assert set(s["segment"] for s in sessions) == set(ai_misuse.SEGMENTS)
    assert all(s["tokens_per_request"] > 0 for s in sessions)
    assert all(0 <= s["prompt_repetition"] <= 1 for s in sessions)


def test_risk_score_separates_abuse_from_legit(sessions):
    legit = [ai_misuse.risk_score(s) for s in sessions if s["segment"] == "legit_user"]
    abuse = [ai_misuse.risk_score(s) for s in sessions if s["segment"] in ai_misuse.ABUSE_SEGMENTS]
    assert sum(legit) / len(legit) < 0.2
    assert sum(abuse) / len(abuse) > 0.55
    assert min(abuse) > max(legit) - 0.35  # overlap, if any, stays small


def test_ai_misuse_evaluation_beats_thresholds(sessions):
    result = ai_misuse.evaluate_ai_sessions(sessions)
    assert result["precision"] > 0.80, result
    assert result["recall"] > 0.75, result
    assert result["false_positive_rate"] < 0.08, result
    assert result["roc_auc"] > 0.90, result
    # Every abuse pattern is caught at a usable rate, not just the easy one.
    for segment in ("token_fraud", "prompt_probe", "agent_abuse"):
        assert result["per_segment"][segment]["recall"] > 0.5, (segment, result["per_segment"][segment])
    # Legitimate users are (almost) never flagged.
    assert result["per_segment"]["legit_user"]["false_positives"] <= 5, result["per_segment"]["legit_user"]


def test_token_fraud_burns_most_tokens(sessions):
    fraud = [s for s in sessions if s["segment"] == "token_fraud"]
    legit = [s for s in sessions if s["segment"] == "legit_user"]
    fraud_burn = sum(s["tokens_per_request"] * s["requests_per_hour"] for s in fraud) / len(fraud)
    legit_burn = sum(s["tokens_per_request"] * s["requests_per_hour"] for s in legit) / len(legit)
    assert fraud_burn > 10 * legit_burn
