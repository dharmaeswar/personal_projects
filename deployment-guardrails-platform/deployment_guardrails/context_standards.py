"""Shared context standards (AGENTS.md / CLAUDE.md).

AI-assisted development is only repeatable when every repo carries
the same context: what the service is, how to build it, how to test
it, how to deploy it, and who owns it. This module checks a repo's
context file against that standard, flags references to services or
files that no longer exist, generates a starter file from the service
registry, and reports adoption across repos -- the measurement that
shows whether the standard is actually being followed.

A context file is plain Markdown. Sections are `## <name>` headings.
Stale references are names from a retired list that still appear in
the text, plus `file://` paths that are not in the known file set.
"""

from __future__ import annotations

# The five sections every repo context file must carry.
REQUIRED_SECTIONS = ["Overview", "Build", "Test", "Deploy", "Ownership"]

# Each section present is worth this many points; 5 sections = 100.
POINTS_PER_SECTION = 20

# A stale reference costs this many points; the verdict also names it.
STALE_REF_PENALTY = 10


def _headings(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("## "):
            out.append(line[3:].strip().lower())
    return out


def check_context(text: str, service: str, known_files: list[str] | None = None,
                  retired_names: list[str] | None = None) -> dict:
    """Check one repo's context file against the shared standard.

    Returns a dict with the score (0-100), the missing sections, the
    stale references found, and a verdict: PASS when every section is
    present and nothing is stale, NEEDS_WORK otherwise.
    """
    headings = _headings(text)
    missing = [s for s in REQUIRED_SECTIONS if s.lower() not in headings]
    score = max(0, 100 - POINTS_PER_SECTION * len(missing))
    stale: list[str] = []
    known = set(known_files or [])
    lowered = text.lower()
    for name in retired_names or []:
        if name.lower() in lowered:
            stale.append(f"retired service: {name}")
    for token in text.split():
        if token.startswith("file://"):
            path = token[len("file://"):].strip("`.,)")
            if known and path not in known:
                stale.append(f"missing file: {path}")
    if stale:
        score = max(0, score - STALE_REF_PENALTY * len(stale))
    return {
        "service": service,
        "score": score,
        "missing_sections": missing,
        "stale_refs": stale,
        "verdict": "PASS" if not missing and not stale else "NEEDS_WORK",
    }


def generate_starter(service: str, owner: str, build_cmd: str,
                      test_cmd: str, deploy_cmd: str) -> str:
    """Generate a starter context file for a service from the registry.

    Every required section is present, so a generated file scores 100
    until someone edits it -- the check above is what keeps it honest.
    """
    return "\n".join([
        f"# {service}",
        "",
        "## Overview",
        f"{service} — owned by {owner}.",
        "",
        "## Build",
        f"```bash\n{build_cmd}\n```",
        "",
        "## Test",
        f"```bash\n{test_cmd}\n```",
        "",
        "## Deploy",
        f"```bash\n{deploy_cmd}\n```",
        "",
        "## Ownership",
        f"Owner: {owner}. On-call: {owner}.",
        "",
    ])


def adoption_report(checks: list[dict]) -> dict:
    """Roll individual context checks up into an adoption report."""
    total = len(checks)
    passing = sum(1 for c in checks if c["verdict"] == "PASS")
    pct = round(100.0 * passing / total, 1) if total else 0.0
    return {
        "total_repos": total,
        "passing_repos": passing,
        "adoption_pct": pct,
        "needs_work": [c["service"] for c in checks if c["verdict"] != "PASS"],
        "average_score": round(sum(c["score"] for c in checks) / total, 1) if total else 0.0,
    }
