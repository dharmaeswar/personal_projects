"""Rule-based failure classification.

Each failure gets one category from its error signature plus its run
history. Rules are ordered: a flaky signature (passed on a neighboring
run) wins over the keyword match, because "fails sometimes" changes the
fix more than the error text does. Anything unmatched is UNKNOWN, never
guessed into a category.
"""

import re

FLAKY = "flaky"
INFRA = "infra"
TIMEOUT = "timeout"
ASSERTION = "assertion"
DEPENDENCY = "dependency"
CONFIG = "config"
UNKNOWN = "unknown"

FailureClass = (FLAKY, INFRA, TIMEOUT, ASSERTION, DEPENDENCY, CONFIG, UNKNOWN)

# (category, compiled pattern) — checked in order after the flaky check.
_RULES = [
    (CONFIG, re.compile(r"missing environment variable|env var|config.*not found|secret.*not set", re.I)),
    (DEPENDENCY, re.compile(r"module not found|no module named|version conflict|incompatible.*version|importerror", re.I)),
    (INFRA, re.compile(r"connection refused|connection pool|pool timeout|no connection available|dns|out of memory|disk full|service unavailable", re.I)),
    (TIMEOUT, re.compile(r"timeout|timed out|deadline exceeded", re.I)),
    (ASSERTION, re.compile(r"assertionerror|assert.*failed|expected .* got|mismatch|does not equal", re.I)),
]


def _is_flaky(test_name, history):
    """True when the same test both passed and failed in the history."""
    seen = {row["status"] for row in history if row.get("test") == test_name}
    return "pass" in seen and "fail" in seen


def classify_failure(result, history=()):
    """Classify one failing result dict.

    ``result`` needs ``test`` and ``error``; ``history`` is a flat list of
    past results (see corpus.flatten_history). Returns one of FailureClass.
    A passing result classifies as None — there is nothing to triage.
    """
    if result.get("status") != "fail":
        return None
    if _is_flaky(result.get("test", ""), history):
        return FLAKY
    error = result.get("error", "") or ""
    for category, pattern in _RULES:
        if pattern.search(error):
            return category
    return UNKNOWN


def classify_run(results, history=()):
    """Classify every failure in a run: {test_name: category}."""
    return {
        row["test"]: classify_failure(row, history)
        for row in results
        if row.get("status") == "fail"
    }
