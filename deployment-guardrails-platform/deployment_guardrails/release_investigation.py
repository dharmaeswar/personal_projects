"""AI-assisted release investigation.

When a release is blocked or a rollout rolls back, the expensive part
is the triage: reading CI logs, matching the failure to a cause, and
deciding what to do next. This module does the deterministic part of
that job -- it classifies the likely cause from log lines and failed
gates, lists the evidence, and writes the next steps -- and it builds
the structured prompt an engineer hands to an LLM for the deep dive.
The prompt is the AI tooling; no model is called here, so the whole
thing runs offline and the classification is reproducible.

Toil is measured, not asserted: the investigation records the manual
triage time the team would have spent against the assisted time, with
the assumption stated next to the number.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Likely cause -> (log keywords, failed-gate keywords, next steps).
# Checked in order; the first cause with a matching signal wins, and
# every matching signal is kept as evidence.
CAUSE_RULES: dict[str, dict[str, list[str] | list[str]]] = {
    "test failure": {
        "log_keywords": ["FAILED", "AssertionError", "test_", "Traceback"],
        "gate_keywords": ["unit test", "test"],
        "next_steps": [
            "Re-run the failing test locally against the release commit",
            "Open the failing test output and name the assertion that broke",
            "Fix the code or the test, then re-run the full suite before re-gating",
        ],
    },
    "unsafe migration": {
        "log_keywords": ["DROP TABLE", "DROP COLUMN", "TRUNCATE", "ALTER COLUMN"],
        "gate_keywords": ["migration"],
        "next_steps": [
            "Rewrite the migration as additive-only (new column, backfill, then drop)",
            "Get the migration reviewed by someone other than the author",
            "Re-run the migration-safety gate before re-gating the release",
        ],
    },
    "config drift": {
        "log_keywords": ["config", "mismatch", "unexpected value", "differs from"],
        "gate_keywords": ["config"],
        "next_steps": [
            "Diff the release config against the last shipped config",
            "Confirm which config value changed and who changed it",
            "Restore the known-good value or get the change reviewed",
        ],
    },
    "stale dependency": {
        "log_keywords": ["outdated", "vulnerable", "major version behind", "CVE"],
        "gate_keywords": ["dependency"],
        "next_steps": [
            "Pin the dependency to the newest version that passes the suite",
            "Run the suite against the bumped version before re-gating",
            "Record the bump in the release notes",
        ],
    },
    "capacity / resource limit": {
        "log_keywords": ["OutOfMemory", "OOM", "CPU limit", "memory limit", "exceeded"],
        "gate_keywords": ["limit"],
        "next_steps": [
            "Check the service's CPU/memory usage against its declared limits",
            "Raise the limit inside the platform cap or fix the leak first",
            "Re-run the load check before re-gating the release",
        ],
    },
    "missing rollback plan": {
        "log_keywords": ["rollback", "no previous version"],
        "gate_keywords": ["rollback"],
        "next_steps": [
            "Name the previous version and the steps to reach it",
            "Confirm the rollback was rehearsed or is rehearsed before shipping",
            "Re-run the readiness gate once the plan is recorded",
        ],
    },
}

# Assumption behind the toil estimate, stated next to the number.
# Manual triage of a blocked release takes about 45 minutes of an
# engineer's time (read logs, match the cause, write next steps);
# the assisted path takes about 10 (read the summary, verify it).
MANUAL_TRIAGE_MINUTES = 45
ASSISTED_TRIAGE_MINUTES = 10


@dataclass
class Investigation:
    release_id: str
    service: str
    version: str
    failed_gates: list[str] = field(default_factory=list)
    cause: str = "unknown"
    evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0
    next_steps: list[str] = field(default_factory=list)
    llm_prompt: str = ""
    manual_minutes: int = MANUAL_TRIAGE_MINUTES
    assisted_minutes: int = ASSISTED_TRIAGE_MINUTES

    @property
    def minutes_saved(self) -> int:
        return max(0, self.manual_minutes - self.assisted_minutes)

    @property
    def toil_cut_pct(self) -> float:
        if self.manual_minutes <= 0:
            return 0.0
        return round(100.0 * self.minutes_saved / self.manual_minutes, 1)


def classify(log_lines: list[str], failed_gates: list[str]) -> tuple[str, list[str], float]:
    """Classify the likely cause of a blocked release.

    Returns (cause, evidence, confidence). Confidence is the share of
    the winning cause's signals that matched, so a cause with one
    keyword hit out of four reads as weak and the caller can see it.
    With no matching signal the cause is "unknown" at 0.0.
    """
    gate_text = " ".join(g.lower() for g in failed_gates)
    best_cause = "unknown"
    best_evidence: list[str] = []
    best_confidence = 0.0
    for cause, rules in CAUSE_RULES.items():
        log_keywords = rules["log_keywords"]  # type: ignore[assignment]
        gate_keywords = rules["gate_keywords"]  # type: ignore[assignment]
        evidence: list[str] = []
        for line in log_lines:
            for keyword in log_keywords:
                if keyword.lower() in line.lower():
                    evidence.append(f"log: {line.strip()}")
                    break
        for keyword in gate_keywords:
            if keyword in gate_text:
                evidence.append(f"failed gate: {keyword}")
        total_signals = len(log_keywords) + len(gate_keywords)
        confidence = round(len(evidence) / total_signals, 2) if total_signals else 0.0
        if evidence and confidence > best_confidence:
            best_cause, best_evidence, best_confidence = cause, evidence, confidence
    # De-duplicate evidence while keeping order.
    seen: set[str] = set()
    unique = [e for e in best_evidence if not (e in seen or seen.add(e))]
    return best_cause, unique, best_confidence


def build_llm_prompt(inv: Investigation, log_lines: list[str]) -> str:
    """Build the structured prompt for an LLM-assisted deep dive.

    The prompt carries the deterministic classification as context,
    the log excerpt, and the questions the model must answer -- so the
    model's output is checked against the known cause instead of
    trusted blindly. No model is called here.
    """
    lines = [
        "You are helping investigate a blocked release. Answer only from the logs below.",
        "",
        f"Service: {inv.service}  Release: {inv.release_id}  Version: {inv.version}",
        f"Failed gates: {', '.join(inv.failed_gates) if inv.failed_gates else 'none recorded'}",
        f"Deterministic classification: {inv.cause} (confidence {inv.confidence:.2f})",
        "Evidence:",
    ]
    for item in inv.evidence:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("Log excerpt:")
    for line in log_lines[:20]:
        lines.append(f"  {line.strip()}")
    lines.extend([
        "",
        "Questions:",
        "1. Does the log support the classification above, or point somewhere else? Quote the line.",
        "2. What is the single most likely root cause, in one sentence?",
        "3. What is the smallest safe next step before re-gating this release?",
        "Do not invent log lines, services, or versions that are not shown above.",
    ])
    return "\n".join(lines)


def investigate(release_id: str, service: str, version: str,
                failed_gates: list[str], log_lines: list[str],
                manual_minutes: int = MANUAL_TRIAGE_MINUTES,
                assisted_minutes: int = ASSISTED_TRIAGE_MINUTES) -> Investigation:
    """Run the full investigation for one blocked release."""
    cause, evidence, confidence = classify(log_lines, failed_gates)
    inv = Investigation(
        release_id=release_id,
        service=service,
        version=version,
        failed_gates=list(failed_gates),
        cause=cause,
        evidence=evidence,
        confidence=confidence,
        next_steps=list(CAUSE_RULES[cause]["next_steps"]) if cause in CAUSE_RULES else [
            "Read the full CI log and name the failing step before re-gating",
            "Ask the release owner which gate they expected to fail",
        ],
        manual_minutes=manual_minutes,
        assisted_minutes=assisted_minutes,
    )
    inv.llm_prompt = build_llm_prompt(inv, log_lines)
    return inv


def render_investigation_md(inv: Investigation) -> str:
    """Render the investigation as a Markdown summary for the release log."""
    lines = [
        f"# Release investigation: {inv.service} {inv.version} ({inv.release_id})",
        "",
        f"- Likely cause: **{inv.cause}** (confidence {inv.confidence:.2f})",
        f"- Failed gates: {', '.join(inv.failed_gates) if inv.failed_gates else 'none recorded'}",
        "- Evidence:",
    ]
    for item in inv.evidence or ["none — no log line or gate matched a known cause"]:
        lines.append(f"  - {item}")
    lines.append("- Next steps:")
    for step in inv.next_steps:
        lines.append(f"  1. {step}")
    lines.append(
        f"- Toil: assisted triage {inv.assisted_minutes} min vs manual "
        f"{inv.manual_minutes} min — {inv.minutes_saved} min saved "
        f"({inv.toil_cut_pct}% cut, estimate)"
    )
    return "\n".join(lines)
