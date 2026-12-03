"""Flaky-test detection from run history.

A test is flaky when it both passes and fails across runs, broken when
it fails every run, and stable when it passes every run. Flaky tests
are quarantined (kept out of the blocking gate) instead of failing
the build on every rerun.
"""
from __future__ import annotations


def flake_rate(history: list) -> float:
    """Fraction of runs that failed; 0.0 when there is no history."""
    if not history:
        return 0.0
    return sum(1 for r in history if not r) / len(history)


def classify(history: list) -> str:
    if not history:
        return "no-data"
    fails = sum(1 for r in history if not r)
    if fails == 0:
        return "stable-pass"
    if fails == len(history):
        return "broken"
    return "flaky"


def find_flaky(histories: dict) -> list:
    """Names of every test whose history classifies as flaky, sorted."""
    return sorted(n for n, h in histories.items() if classify(h) == "flaky")


def quarantine(flaky_tests: list) -> list:
    """Quarantine list: flaky tests run non-blocking with a note."""
    return [{"test": n, "action": "quarantine-non-blocking"} for n in flaky_tests]
