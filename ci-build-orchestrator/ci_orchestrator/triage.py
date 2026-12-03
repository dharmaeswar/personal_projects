"""Failure triage: classify a failed step from its log text.

Keyword rules, in order: infrastructure signals first (network, disk,
memory, lost worker), then timeouts, then test assertions, then a bare
non-zero exit. Anything else is unknown, never guessed as a test bug.
"""
from __future__ import annotations

INFRA_SIGNS = (
    "connection refused",
    "connection reset",
    "dns",
    "no space left",
    "disk full",
    "out of memory",
    "oom",
    "killed",
    "worker lost",
    "agent offline",
    "network unreachable",
)


def triage(log: str) -> dict:
    text = (log or "").lower()
    if any(k in text for k in INFRA_SIGNS):
        return {
            "category": "infra",
            "reason": "log points at infrastructure (network, disk, memory or worker loss)",
        }
    if "timed out" in text or "timeout" in text:
        return {
            "category": "timeout",
            "reason": "step exceeded its time budget",
        }
    if any(
        k in text
        for k in ("assertionerror", "assert ", "expected ", "test failed", "traceback")
    ):
        return {
            "category": "test",
            "reason": "log shows a test assertion or test failure",
        }
    if "exit code" in text:
        return {
            "category": "test",
            "reason": "step exited non-zero without infra signals",
        }
    return {"category": "unknown", "reason": "no infra, timeout or test signal in the log"}
