"""Detection rules: correlate events into findings.

Each rule states what it covers and what it misses — a rule that fires
is a finding, not a verdict. Rules run over a small sliding window of
recent events per pid so correlation is cheap and bounded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .events import Event, EventKind


@dataclass
class Finding:
    rule: str
    severity: str  # low | medium | high
    pid: int
    exe: str
    detail: str
    event_ids: list[int] = field(default_factory=list)


class Rule:
    name: str = "base"
    covers: str = ""
    misses: str = ""

    def check(self, event: Event, window: list[Event]) -> Finding | None:
        raise NotImplementedError


class UnsignedExecOutbound(Rule):
    """Unsigned binary from a suspicious path that then connects out.

    Covers: the classic dropper pattern — exec from /tmp or /dev/shm
    followed by an outbound connection from the same pid.
    Misses: signed malware, in-memory-only execution, slow exfiltration
    spread over hours (window is minutes, not hours).
    """

    name = "unsigned_exec_outbound"
    covers = "unsigned exec from /tmp, /dev/shm, /var/tmp followed by outbound network connect from the same pid"
    misses = "signed binaries, fileless execution, exfiltration outside the correlation window"

    def check(self, event: Event, window: list[Event]) -> Finding | None:
        if event.kind is not EventKind.NETWORK_CONNECT:
            return None
        if event.signed or not event.is_suspicious_path():
            return None
        prior = [e for e in window
                 if e.pid == event.pid and e.kind is EventKind.PROCESS_EXEC
                 and e.exe == event.exe]
        if not prior:
            return None
        return Finding(
            self.name, "high", event.pid, event.exe,
            f"Unsigned binary {event.exe} executed then connected to "
            f"{event.path} within the correlation window.",
            [e.event_id for e in prior] + [event.event_id],
        )


class FileAccessBurst(Rule):
    """Many file opens from one pid in a short window.

    Covers: bulk read / staging behaviour (e.g. a process sweeping
    sensitive files). Misses: slow reads spread out over time, and
    legitimate bulk readers (backups, indexers) — those need an
    allowlist, which this rule does not have. One burst yields one
    finding: refires from the same pid are suppressed for 2s so a
    single burst does not spam the telemetry stream.
    """

    name = "file_access_burst"
    covers = "10+ file opens from one pid within 0.5 seconds"
    misses = "slow exfiltration, allowlisted bulk readers (no allowlist yet)"

    def __init__(self, threshold: int = 10, window_s: float = 0.5,
                 cooldown_s: float = 2.0):
        self.threshold = threshold
        self.window_s = window_s
        self.cooldown_s = cooldown_s
        self._last_fired: dict[int, float] = {}

    def check(self, event: Event, window: list[Event]) -> Finding | None:
        if event.kind is not EventKind.FILE_OPEN:
            return None
        last = self._last_fired.get(event.pid)
        if last is not None and event.timestamp - last < self.cooldown_s:
            return None
        recent = [e for e in window
                  if e.pid == event.pid and e.kind is EventKind.FILE_OPEN
                  and event.timestamp - e.timestamp <= self.window_s]
        if len(recent) < self.threshold:
            return None
        self._last_fired[event.pid] = event.timestamp
        return Finding(
            self.name, "medium", event.pid, event.exe,
            f"{len(recent)} file opens from pid {event.pid} in "
            f"{self.window_s:g}s (latest: {event.path}).",
            [e.event_id for e in recent],
        )


class SuspiciousParentChain(Rule):
    """A process whose parent chain contains an unexpected intermediary.

    Covers: exec chains that jump through an interpreter or shell in a
    way the seeded process tree does not expect (e.g. a web server
    spawning a shell). Misses: any chain the static tree allows; this
    rule only knows the seeded parent map, not a real process tree.
    """

    name = "suspicious_parent_chain"
    covers = "exec whose ppid does not match the known parent for that exe"
    misses = "chains the static parent map allows; real process trees change at runtime"

    # exe -> allowed ppids in the seeded world (see events._PROCESSES).
    # nginx has two legitimate shapes: the master (ppid 1) and a worker
    # (ppid 300, the master). Both are allowed; anything else fires.
    _EXPECTED_PARENTS = {"/usr/bin/bash": {100}, "/usr/bin/python3": {210},
                         "/usr/bin/curl": {210}, "/usr/sbin/nginx": {1, 300}}

    def check(self, event: Event, window: list[Event]) -> Finding | None:
        if event.kind is not EventKind.PROCESS_EXEC:
            return None
        expected = self._EXPECTED_PARENTS.get(event.exe)
        if expected is None or event.ppid in expected:
            return None
        return Finding(
            self.name, "medium", event.pid, event.exe,
            f"{event.exe} spawned by pid {event.ppid}, expected parent "
            f"pid(s) {sorted(expected)}.",
            [event.event_id],
        )


ALL_RULES: list[Rule] = [
    UnsignedExecOutbound(),
    FileAccessBurst(),
    SuspiciousParentChain(),
]


def run_rules(event: Event, window: list[Event],
              rules: list[Rule] | None = None) -> list[Finding]:
    """Run every rule over `event` against the recent-event window."""
    findings = []
    for rule in rules or ALL_RULES:
        found = rule.check(event, window)
        if found is not None:
            findings.append(found)
    return findings
