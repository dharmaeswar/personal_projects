"""AI-agent-workflow abuse detection (added Dec 3, 2026, for the Notion
Software Engineer, Trust & Safety role).

The same Trust & Safety question as the bot pipeline, aimed at AI
workflows instead of web traffic: which AI sessions are legitimate
member use, and which are token fraud, prompt-probing, or automated
agent abuse? Signals are token burn, request burst rate, error/refusal
rates, and prompt repetition — scored with a transparent weighted rule
(no black box), then evaluated on precision/recall/false-positive rate
with the same evaluation module the bot pipeline uses.

All sessions are synthetic (fixed seed). The generator plants three
abuse patterns with known size so every estimate can be checked:
token fraud burns far more tokens per hour than a human, prompt
probes fail and get refused at high rates, and agent abuse loops
repetitive prompts at machine speed. Nothing here describes real
Notion users, real traffic, or a real deployment.
"""
import math
import random

from botdetect import evaluation

SEGMENTS = ("legit_user", "token_fraud", "prompt_probe", "agent_abuse")
ABUSE_SEGMENTS = {"token_fraud", "prompt_probe", "agent_abuse"}
DEFAULT_THRESHOLD = 0.35


def _gauss(rng, mean, sd, low=None, high=None):
    value = rng.gauss(mean, sd)
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def generate_ai_sessions(n=600, seed=20261203):
    """Seeded synthetic AI-workflow sessions. Returns a list of dicts."""
    rng = random.Random(seed)
    sessions = []
    for i in range(n):
        roll = rng.random()
        if roll < 0.55:
            segment = "legit_user"
        elif roll < 0.70:
            segment = "token_fraud"
        elif roll < 0.85:
            segment = "prompt_probe"
        else:
            segment = "agent_abuse"

        if segment == "legit_user":
            rec = {
                "tokens_per_request": _gauss(rng, 800, 300, 50),
                "requests_per_hour": _gauss(rng, 8, 4, 1),
                "error_rate": _gauss(rng, 0.02, 0.01, 0, 0.08),
                "refusal_rate": _gauss(rng, 0.01, 0.01, 0, 0.05),
                "night_share": _gauss(rng, 0.15, 0.10, 0, 0.6),
                "prompt_repetition": _gauss(rng, 0.10, 0.05, 0, 0.4),
                "session_minutes": _gauss(rng, 25, 10, 2),
            }
        elif segment == "token_fraud":
            rec = {
                "tokens_per_request": _gauss(rng, 6000, 1500, 2000),
                "requests_per_hour": _gauss(rng, 60, 20, 15),
                "error_rate": _gauss(rng, 0.05, 0.02, 0, 0.15),
                "refusal_rate": _gauss(rng, 0.02, 0.01, 0, 0.08),
                "night_share": _gauss(rng, 0.60, 0.15, 0.1, 1.0),
                "prompt_repetition": _gauss(rng, 0.30, 0.10, 0, 0.7),
                "session_minutes": _gauss(rng, 120, 30, 20),
            }
        elif segment == "prompt_probe":
            rec = {
                "tokens_per_request": _gauss(rng, 300, 100, 50),
                "requests_per_hour": _gauss(rng, 120, 40, 30),
                "error_rate": _gauss(rng, 0.35, 0.10, 0.05, 0.7),
                "refusal_rate": _gauss(rng, 0.45, 0.12, 0.05, 0.9),
                "night_share": _gauss(rng, 0.50, 0.15, 0.05, 0.95),
                "prompt_repetition": _gauss(rng, 0.80, 0.10, 0.3, 1.0),
                "session_minutes": _gauss(rng, 40, 15, 5),
            }
        else:  # agent_abuse: automated loops at machine speed
            rec = {
                "tokens_per_request": _gauss(rng, 2500, 800, 500),
                "requests_per_hour": _gauss(rng, 200, 60, 60),
                "error_rate": _gauss(rng, 0.10, 0.04, 0, 0.3),
                "refusal_rate": _gauss(rng, 0.05, 0.02, 0, 0.15),
                "night_share": _gauss(rng, 0.70, 0.12, 0.2, 1.0),
                "prompt_repetition": _gauss(rng, 0.90, 0.06, 0.5, 1.0),
                "session_minutes": _gauss(rng, 180, 40, 30),
            }
        rec["session_id"] = "ai-%04d" % i
        rec["segment"] = segment
        sessions.append(rec)
    return sessions


def risk_score(session):
    """Transparent 0..1 abuse risk score from four signals.

    Token burn (log tokens/hour) carries the most weight: a human
    burns ~6k tokens/hour, token fraud ~360k. Error/refusal rate
    catches probing, burst rate catches machine-speed loops, and
    prompt repetition catches automated replay.
    """
    tokens_per_hour = session["tokens_per_request"] * session["requests_per_hour"]
    token_component = min(1.0, max(0.0, (math.log10(max(1, tokens_per_hour)) - 3.5) / 2.5))
    error_component = min(1.0, (session["error_rate"] + session["refusal_rate"]) / 0.5)
    burst_component = min(1.0, session["requests_per_hour"] / 100.0)
    repetition = min(1.0, max(0.0, session["prompt_repetition"]))
    score = (
        0.45 * token_component
        + 0.20 * error_component
        + 0.20 * burst_component
        + 0.15 * repetition
    )
    return round(score, 3)


def evaluate_ai_sessions(sessions, threshold=DEFAULT_THRESHOLD):
    """Score every session and evaluate at the operating threshold."""
    scores = [risk_score(s) for s in sessions]
    labels = [1 if s["segment"] in ABUSE_SEGMENTS else 0 for s in sessions]
    segments = [s["segment"] for s in sessions]
    result = evaluation.evaluate(scores, labels, segments, threshold)
    result["mean_risk_by_segment"] = {
        segment: round(
            sum(risk_score(s) for s in sessions if s["segment"] == segment)
            / max(1, sum(1 for s in sessions if s["segment"] == segment)),
            3,
        )
        for segment in SEGMENTS
    }
    return result
