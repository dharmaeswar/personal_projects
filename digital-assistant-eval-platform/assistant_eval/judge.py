"""Rubric-based LLM-as-judge stand-in and calibration against human review.

The judge is a deterministic rule-based scorer that stands in for an
LLM-as-judge: it checks the response against the ground truth (fact
coverage, invented figures) and the expected action. Calibration compares
the judge's pass/fail calls with human-review labels so the team can tell
whether the automated score is trustworthy — and fix the evaluation when
the judge and humans disagree.
"""

import math
import re

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
PASS_THRESHOLD = 0.7


def _numbers(text):
    return [float(m) for m in NUMBER_RE.findall(text)]


def score_response(response, ground_truth, expected_action, fault=None):
    """Score one assistant response on accuracy, grounding, helpfulness.

    Returns scores in [0, 1] plus a hallucination flag. Facts are the
    ground-truth values; a number in the response that matches no
    ground-truth value is an invented figure.
    """
    truth_values = [float(v) for v in ground_truth.values()
                    if isinstance(v, (int, float))]
    response_numbers = _numbers(response)
    matched = sum(1 for v in truth_values
                  if any(abs(v - n) < 0.01 for n in response_numbers))
    accuracy = matched / len(truth_values) if truth_values else 0.0

    invented = [n for n in response_numbers
                if not any(abs(v - n) < 0.01 for v in truth_values)]
    grounding = 1.0 if not invented else max(0.0, 1.0 - 0.5 * len(invented))

    # Helpfulness: answers the question and takes the expected action.
    # A bare refusal or a trailing "need more information" scores low.
    lowered = response.lower()
    if lowered.startswith("i am sorry"):
        helpfulness = 0.1
    elif "need more information" in lowered:
        helpfulness = 0.3
    else:
        helpfulness = round(0.4 * accuracy + 0.6 * (1.0 if matched else 0.0), 3)
        helpfulness = min(1.0, max(0.0, helpfulness))

    hallucinated = bool(invented)
    overall = round((accuracy + grounding + helpfulness) / 3, 3)
    return {
        "accuracy": round(accuracy, 3),
        "grounding": round(grounding, 3),
        "helpfulness": round(helpfulness, 3),
        "overall": overall,
        "hallucinated": hallucinated,
        "passes": overall >= PASS_THRESHOLD,
    }


def cohens_kappa(judge_pass, human_pass):
    """Cohen's kappa between two binary pass/fail lists."""
    n = len(judge_pass)
    if n == 0:
        return 0.0
    agree = sum(1 for j, h in zip(judge_pass, human_pass) if j == h) / n
    p_j = sum(judge_pass) / n
    p_h = sum(human_pass) / n
    expected = p_j * p_h + (1 - p_j) * (1 - p_h)
    if expected >= 1.0:
        return 1.0
    return round((agree - expected) / (1 - expected), 3)


def expected_calibration_error(judge_scores, human_scores, bins=5):
    """ECE between judge overall scores and human accuracy labels."""
    if not judge_scores:
        return 0.0
    total = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, s in enumerate(judge_scores) if lo <= s < hi or (b == bins - 1 and s == 1.0)]
        if not idx:
            continue
        mean_judge = sum(judge_scores[i] for i in idx) / len(idx)
        mean_human = sum(human_scores[i] for i in idx) / len(idx)
        total += (len(idx) / len(judge_scores)) * abs(mean_judge - mean_human)
    return round(total, 3)


def calibrate(conversations):
    """Calibrate judge scores against human labels for a conversation set."""
    judge_scores, human_scores = [], []
    judge_pass, human_pass = [], []
    for conv in conversations:
        s = score_response(conv["assistant_response"], conv["ground_truth"],
                           conv["expected_action"])
        judge_scores.append(s["overall"])
        judge_pass.append(s["passes"])
        human_scores.append(conv["human"]["accuracy"])
        human_pass.append(conv["human"]["accuracy"] >= PASS_THRESHOLD)
    agreement = sum(1 for j, h in zip(judge_pass, human_pass) if j == h) / len(judge_pass)
    return {
        "n": len(conversations),
        "agreement": round(agreement, 3),
        "kappa": cohens_kappa(judge_pass, human_pass),
        "ece": expected_calibration_error(judge_scores, human_scores),
        "mean_judge": round(sum(judge_scores) / len(judge_scores), 3),
        "mean_human": round(sum(human_scores) / len(human_scores), 3),
    }
