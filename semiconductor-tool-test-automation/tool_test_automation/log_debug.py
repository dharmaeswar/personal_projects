"""Equipment debug-log parsing and failure triage.

Parses log lines of the form::

    2026-12-09 10:00:01 [ERROR] chamber: heater timeout after 30s

Counts entries by level and module, and ranks error signatures —
messages with numbers normalised to ``#`` — so the most frequent
failure mode stands out first. Unparseable lines are counted, not
dropped silently.
"""

import re
from collections import Counter

LINE_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) "
    r"\[(INFO|WARN|ERROR|DEBUG)\] (\w+): (.*)$")
NUMBER_RE = re.compile(r"\d+")


def parse_log(text):
    """Parse log text. Returns {"entries": [...], "unparsed": int}."""
    entries = []
    unparsed = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = LINE_RE.match(line)
        if not match:
            unparsed += 1
            continue
        entries.append({
            "timestamp": match.group(1),
            "level": match.group(2),
            "module": match.group(3),
            "message": match.group(4),
        })
    return {"entries": entries, "unparsed": unparsed}


def signature(message):
    """Normalise a message into a failure signature."""
    return NUMBER_RE.sub("#", message).strip().lower()


def triage(parsed):
    """Summarise parsed log output.

    Returns {"total", "by_level", "by_module", "top_errors",
    "unparsed"} where top_errors is a list of (signature, count)
    pairs for ERROR entries, most frequent first.
    """
    entries = parsed["entries"]
    by_level = Counter(e["level"] for e in entries)
    by_module = Counter(e["module"] for e in entries)
    error_sigs = Counter(
        signature(e["message"]) for e in entries
        if e["level"] == "ERROR")
    return {
        "total": len(entries),
        "by_level": dict(sorted(by_level.items())),
        "by_module": dict(sorted(by_module.items())),
        "top_errors": error_sigs.most_common(),
        "unparsed": parsed["unparsed"],
    }
