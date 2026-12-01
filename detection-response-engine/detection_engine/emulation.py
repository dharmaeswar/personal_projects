"""Adversary emulation: replay scripted attack sequences and check which
detections fire. This is how a detection team validates coverage — an
emulated attack that produces no finding is a visibility gap, not a pass.

Each scenario states the rules it SHOULD trigger. The report lists, per
scenario, expected vs fired, and names any gap in plain words.
"""
from __future__ import annotations

from . import rules, telemetry

SCENARIOS = [
    {
        "name": "credential-stuffing",
        "expected_rules": {"R-002"},
        "events": [
            {"event_id": "emu-cs-1", "ts": 1000, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
            {"event_id": "emu-cs-2", "ts": 1060, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
            {"event_id": "emu-cs-3", "ts": 1120, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
            {"event_id": "emu-cs-4", "ts": 1180, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
            {"event_id": "emu-cs-5", "ts": 1240, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
            {"event_id": "emu-cs-6", "ts": 1300, "source": "identity",
             "actor": "victim.one", "asset": "idp", "action": "login",
             "outcome": "failure", "ip": "198.51.100.9", "country": "RU",
             "asn": "AS99999", "details": {"mfa": "none", "method": "password"}},
        ],
    },
    {
        "name": "stolen-session-privilege-escalation",
        "expected_rules": {"R-001", "R-003", "R-004"},
        "events": [
            {"event_id": "emu-pe-1", "ts": 2000, "source": "identity",
             "actor": "victim.two", "asset": "idp", "action": "login",
             "outcome": "success", "ip": "203.0.113.20", "country": "US",
             "asn": "AS12345", "details": {"mfa": "push", "method": "sso"}},
            {"event_id": "emu-pe-2", "ts": 2600, "source": "identity",
             "actor": "victim.two", "asset": "idp", "action": "login",
             "outcome": "success", "ip": "91.200.30.4", "country": "DE",
             "asn": "AS31313", "details": {"mfa": "push", "method": "sso"}},
            {"event_id": "emu-pe-3", "ts": 2700, "source": "cloud",
             "actor": "victim.two", "asset": "aws:iam", "action": "AttachUserPolicy",
             "outcome": "success", "ip": "91.200.30.4", "country": "DE",
             "asn": "AS31313",
             "details": {"policy_arn": "arn:aws:iam::aws:policy/AdministratorAccess"}},
        ],
    },
    {
        "name": "benign-admin-work",
        "expected_rules": set(),
        "events": [
            {"event_id": "emu-bn-1", "ts": 3000, "source": "identity",
             "actor": "sec-admin", "asset": "idp", "action": "login",
             "outcome": "success", "ip": "10.0.0.5", "country": "US",
             "asn": "AS12345", "details": {"mfa": "push", "method": "sso"}},
            {"event_id": "emu-bn-2", "ts": 3100, "source": "cloud",
             "actor": "sec-admin", "asset": "aws:iam", "action": "AttachUserPolicy",
             "outcome": "success", "ip": "10.0.0.5", "country": "US",
             "asn": "AS12345",
             "details": {"policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess"}},
        ],
    },
    {
        "name": "benign-same-country-travel",
        "expected_rules": set(),
        "events": [
            # alice.chen is a known actor with a known baseline ASN, so
            # same-country logins from her usual ASN stay quiet. (A
            # first-seen actor has no baseline, so R-004 would fire on
            # their first login — a known tuning gap, see README.)
            {"event_id": "emu-tr-1", "ts": 4000, "source": "identity",
             "actor": "alice.chen", "asset": "idp", "action": "login",
             "outcome": "success", "ip": "203.0.113.30", "country": "US",
             "asn": "AS12345", "details": {"mfa": "push", "method": "sso"}},
            {"event_id": "emu-tr-2", "ts": 5000, "source": "identity",
             "actor": "alice.chen", "asset": "idp", "action": "login",
             "outcome": "success", "ip": "203.0.113.31", "country": "US",
             "asn": "AS12345", "details": {"mfa": "push", "method": "sso"}},
        ],
    },
]


def run_scenario(scenario: dict) -> dict:
    findings = rules.evaluate_all(scenario["events"])
    fired = {f["rule_id"] for f in findings}
    expected = set(scenario["expected_rules"])
    return {
        "scenario": scenario["name"],
        "expected": sorted(expected),
        "fired": sorted(fired),
        "missing": sorted(expected - fired),
        "unexpected": sorted(fired - expected),
        "passed": expected == fired,
        "findings": len(findings),
    }


def run_all() -> list[dict]:
    return [run_scenario(s) for s in SCENARIOS]


def validate_full_dataset() -> dict:
    """Run the rules over the generated telemetry and report coverage."""
    events = telemetry.generate_all()
    findings = rules.dedupe(rules.evaluate_all(events))
    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f["rule_id"]] = by_rule.get(f["rule_id"], 0) + 1
    return {
        "events": len(events),
        "findings": len(findings),
        "by_rule": by_rule,
        "rules_with_no_finding": [r[0] for r in rules.RULES if r[0] not in by_rule],
    }
