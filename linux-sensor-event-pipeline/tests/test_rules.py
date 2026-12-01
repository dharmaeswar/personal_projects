"""Tests for the detection rules."""

from linux_sensor.events import Event, EventKind, generate_events
from linux_sensor.rules import (FileAccessBurst, SuspiciousParentChain,
                                UnsignedExecOutbound, run_rules)


def _ev(eid, kind, pid, ppid, exe, ts, path="", signed=True):
    return Event(eid, kind, ts, pid, ppid, exe, "dharma", path, 0, signed)


def test_unsigned_exec_outbound_fires():
    rule = UnsignedExecOutbound()
    exec_ev = _ev(1, EventKind.PROCESS_EXEC, 900, 211, "/tmp/.hidden/updater", 1.0, signed=False)
    net_ev = _ev(2, EventKind.NETWORK_CONNECT, 900, 211, "/tmp/.hidden/updater", 1.002,
                 path="203.0.113.44:4444", signed=False)
    finding = rule.check(net_ev, [exec_ev])
    assert finding is not None
    assert finding.severity == "high"
    assert finding.event_ids == [1, 2]


def test_unsigned_exec_outbound_ignores_signed():
    rule = UnsignedExecOutbound()
    exec_ev = _ev(1, EventKind.PROCESS_EXEC, 900, 211, "/tmp/tool", 1.0, signed=True)
    net_ev = _ev(2, EventKind.NETWORK_CONNECT, 900, 211, "/tmp/tool", 1.002,
                 path="10.0.0.8:443", signed=True)
    assert rule.check(net_ev, [exec_ev]) is None


def test_unsigned_exec_outbound_ignores_trusted_path():
    rule = UnsignedExecOutbound()
    exec_ev = _ev(1, EventKind.PROCESS_EXEC, 100, 1, "/usr/bin/curl", 1.0, signed=False)
    net_ev = _ev(2, EventKind.NETWORK_CONNECT, 100, 1, "/usr/bin/curl", 1.002,
                 path="10.0.0.8:443", signed=False)
    assert rule.check(net_ev, [exec_ev]) is None


def test_file_burst_fires_at_threshold():
    rule = FileAccessBurst(threshold=10, window_s=1.0)
    window = [_ev(i, EventKind.FILE_OPEN, 211, 210, "/usr/bin/python3", 1.0 + i * 0.02,
                  path=f"/etc/shadow.{i}") for i in range(10)]
    finding = rule.check(window[-1], window)
    assert finding is not None
    assert finding.severity == "medium"


def test_file_burst_below_threshold_quiet():
    rule = FileAccessBurst(threshold=10, window_s=1.0)
    window = [_ev(i, EventKind.FILE_OPEN, 211, 210, "/usr/bin/python3", 1.0 + i * 0.02)
              for i in range(9)]
    assert rule.check(window[-1], window) is None


def test_suspicious_parent_chain_fires():
    rule = SuspiciousParentChain()
    ev = _ev(1, EventKind.PROCESS_EXEC, 500, 300, "/usr/bin/bash", 1.0)
    finding = rule.check(ev, [ev])
    assert finding is not None
    assert "expected parent" in finding.detail


def test_suspicious_parent_chain_quiet_for_expected_parent():
    rule = SuspiciousParentChain()
    ev = _ev(1, EventKind.PROCESS_EXEC, 210, 100, "/usr/bin/bash", 1.0)
    assert rule.check(ev, [ev]) is None


def test_planted_patterns_fire_end_to_end():
    events = generate_events(500, seed=7)
    findings = []
    window = []
    for ev in events:
        window.append(ev)
        findings.extend(run_rules(ev, window[-200:]))
    rules_fired = {f.rule for f in findings}
    assert "unsigned_exec_outbound" in rules_fired
    assert "file_access_burst" in rules_fired


def test_benign_stream_fires_nothing():
    # Strip the two planted patterns out; the remaining stream is the
    # benign background traffic and must fire no rule.
    events = [e for e in generate_events(200, seed=7)
              if e.exe != "/tmp/.hidden/updater"
              and not e.path.startswith("/etc/shadow.")]
    findings = []
    window = []
    for ev in events:
        window.append(ev)
        findings.extend(run_rules(ev, window[-200:]))
    assert findings == []
