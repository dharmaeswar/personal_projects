"""Detection rules, written as code with tests.

Each rule states what it covers AND what it misses — a detection is only
useful if the responder knows its blind spots. Rules evaluate a list of
normalized events and return findings. Finding ids are deterministic
(rule + actor + asset + hour bucket) so the pipeline can dedupe.
"""
from __future__ import annotations

import hashlib
import json

ADMIN_ACTORS = {"sec-admin", "deploy-bot"}
# ASNs each actor has legitimately used before (baseline, from history).
KNOWN_ASNS = {
    "alice.chen": {"AS12345"},
    "bob.okafor": {"AS12345"},
    "carol.diaz": {"AS67890"},
    "dave.kim": {"AS12345"},
    "deploy-bot": {"AS12345"},
    "sec-admin": {"AS12345"},
    "victim.two": {"AS12345"},
}
PRIVILEGED_ACTIONS = {"AttachUserPolicy", "PutUserPolicy", "CreateAccessKey",
                      "CreateUser", "AttachRolePolicy"}


def _finding_id(rule_id, actor, asset, ts):
    bucket = ts // 3600
    raw = f"{rule_id}|{actor}|{asset}|{bucket}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _finding(rule_id, severity, actor, asset, ts, summary, evidence):
    return {
        "finding_id": _finding_id(rule_id, actor, asset, ts),
        "rule_id": rule_id,
        "severity": severity,
        "actor": actor,
        "asset": asset,
        "ts": ts,
        "summary": summary,
        "evidence": evidence,
    }


def rule_impossible_travel(events):
    """R-001 HIGH: same actor logs in from two countries within 60 minutes."""
    logins = sorted(
        (e for e in events if e["source"] == "identity"
         and e["action"] == "login" and e["outcome"] == "success"),
        key=lambda e: e["ts"])
    findings = []
    by_actor: dict[str, list] = {}
    for e in logins:
        by_actor.setdefault(e["actor"], []).append(e)
    for actor, evs in by_actor.items():
        for a, b in zip(evs, evs[1:]):
            if a["country"] != b["country"] and b["ts"] - a["ts"] <= 3600:
                findings.append(_finding(
                    "R-001", "high", actor, "idp", b["ts"],
                    f"{actor} logged in from {a['country']} and {b['country']} "
                    f"{b['ts'] - a['ts']}s apart",
                    {"first": a["event_id"], "second": b["event_id"],
                     "countries": [a["country"], b["country"]],
                     "gap_seconds": b["ts"] - a["ts"]}))
    return findings


def rule_failed_login_burst(events):
    """R-002 HIGH: 5+ failed logins for one actor within 10 minutes."""
    fails = sorted(
        (e for e in events if e["source"] == "identity"
         and e["action"] == "login" and e["outcome"] == "failure"),
        key=lambda e: e["ts"])
    findings = []
    by_actor: dict[str, list] = {}
    for e in fails:
        by_actor.setdefault(e["actor"], []).append(e)
    for actor, evs in by_actor.items():
        for i in range(len(evs)):
            window = [e for e in evs[i:] if e["ts"] - evs[i]["ts"] <= 600]
            if len(window) >= 5:
                findings.append(_finding(
                    "R-002", "high", actor, "idp", window[-1]["ts"],
                    f"{actor} had {len(window)} failed logins in "
                    f"{window[-1]['ts'] - window[0]['ts']}s from {window[0]['ip']}",
                    {"event_ids": [e["event_id"] for e in window],
                     "count": len(window), "ip": window[0]["ip"]}))
                break
    return findings


def rule_privilege_escalation(events):
    """R-003 CRITICAL: non-admin actor performs a privileged IAM action."""
    findings = []
    for e in events:
        if (e["source"] == "cloud" and e["action"] in PRIVILEGED_ACTIONS
                and e["actor"] not in ADMIN_ACTORS):
            findings.append(_finding(
                "R-003", "critical", e["actor"], e["asset"], e["ts"],
                f"{e['actor']} ran privileged IAM action {e['action']} "
                f"from {e['country']}",
                {"event_id": e["event_id"], "action": e["action"],
                 "ip": e["ip"], "details": e["details"]}))
    return findings


def rule_new_asn_login(events):
    """R-004 MEDIUM: successful login from an ASN never seen for that actor."""
    findings = []
    for e in events:
        if (e["source"] == "identity" and e["action"] == "login"
                and e["outcome"] == "success"):
            # No baseline for this actor: cannot call an ASN "new".
            if e["actor"] not in KNOWN_ASNS:
                continue
            known = KNOWN_ASNS[e["actor"]]
            if e["asn"] and e["asn"] not in known:
                findings.append(_finding(
                    "R-004", "medium", e["actor"], "idp", e["ts"],
                    f"{e['actor']} logged in from new ASN {e['asn']} "
                    f"({e['country']})",
                    {"event_id": e["event_id"], "asn": e["asn"],
                     "country": e["country"], "ip": e["ip"]}))
    return findings


def rule_mfa_fatigue(events):
    """R-005 HIGH: MFA push denied, then a successful login within 5 minutes."""
    findings = []
    by_actor: dict[str, list] = {}
    for e in events:
        if e["source"] == "identity" and e["action"] == "login":
            by_actor.setdefault(e["actor"], []).append(e)
    for actor, evs in by_actor.items():
        evs = sorted(evs, key=lambda e: e["ts"])
        for a, b in zip(evs, evs[1:]):
            if (a["details"].get("mfa") == "push_denied"
                    and b["outcome"] == "success"
                    and b["details"].get("mfa") == "push"
                    and 0 < b["ts"] - a["ts"] <= 300):
                findings.append(_finding(
                    "R-005", "high", actor, "idp", b["ts"],
                    f"{actor} had an MFA push denied then approved "
                    f"{b['ts'] - a['ts']}s later",
                    {"denied_event": a["event_id"],
                     "approved_event": b["event_id"],
                     "gap_seconds": b["ts"] - a["ts"]}))
    return findings


def rule_suspicious_process_chain(events):
    """R-006 HIGH: download from an external host, then execute, on one host."""
    execs = sorted(
        (e for e in events if e["source"] == "endpoint"
         and e["action"] == "process_exec"),
        key=lambda e: e["ts"])
    findings = []
    by_host: dict[str, list] = {}
    for e in execs:
        by_host.setdefault(e["asset"], []).append(e)
    for host, evs in by_host.items():
        for a, b in zip(evs, evs[1:]):
            cmd_a = a["details"].get("command", "")
            cmd_b = b["details"].get("command", "")
            if ("curl" in cmd_a and "http" in cmd_a
                    and "chmod +x" in cmd_b
                    and b["ts"] - a["ts"] <= 600):
                findings.append(_finding(
                    "R-006", "high", b["actor"], host, b["ts"],
                    f"Download-and-execute chain on {host}: {cmd_a} then {cmd_b}",
                    {"download_event": a["event_id"],
                     "execute_event": b["event_id"],
                     "gap_seconds": b["ts"] - a["ts"]}))
    return findings


def rule_build_secret_exfil(events):
    """R-007 CRITICAL: human actor accesses a build secret or downloads an
    artifact from an external IP (not a CI runner)."""
    findings = []
    for e in events:
        if e["source"] != "build":
            continue
        external = not (e["ip"].startswith("10.") or e["ip"].startswith("192.168."))
        if e["action"] in ("secret_access", "artifact_download") and external:
            findings.append(_finding(
                "R-007", "critical", e["actor"], e["asset"], e["ts"],
                f"{e['actor']} did {e['action']} from external IP {e['ip']}",
                {"event_id": e["event_id"], "action": e["action"],
                 "ip": e["ip"], "details": e["details"]}))
    return findings


RULES = [
    ("R-001", "Impossible travel", "high",
     "Covers: credential theft used from a second country shortly after a "
     "legit login. Misses: travel via VPN exit in the same country, and "
     "slow attacks spaced over an hour."),
    ("R-002", "Failed-login burst", "high",
     "Covers: password spraying / brute force against one account. Misses: "
     "low-and-slow guessing spread over hours, and spraying across many accounts."),
    ("R-003", "Privilege escalation (IAM)", "critical",
     "Covers: non-admin actors granting themselves admin rights or keys. "
     "Misses: escalation through an already-admin service role, and "
     "actions taken before this telemetry window."),
    ("R-004", "Login from new ASN", "medium",
     "Covers: first use of a new network for an actor. Misses: attackers "
     "on the victim's usual ASN, and legitimate travel (tune with an allowlist)."),
    ("R-005", "MFA fatigue (push phishing)", "high",
     "Covers: a denied push followed quickly by an approved one. Misses: "
     "attacks where the victim approves the first push, and SMS-based MFA."),
    ("R-006", "Download-and-execute chain", "high",
     "Covers: curl-download then chmod +x on one host. Misses: downloads "
     "over other tools (wget, python), and execution delayed past 10 minutes."),
    ("R-007", "Build secret / artifact exfiltration", "critical",
     "Covers: human actors pulling build secrets or artifacts from outside "
     "the runner network. Misses: exfiltration through an allowed runner IP, "
     "and secrets copied out of a build log."),
]

_EVALUATORS = {
    "R-001": rule_impossible_travel,
    "R-002": rule_failed_login_burst,
    "R-003": rule_privilege_escalation,
    "R-004": rule_new_asn_login,
    "R-005": rule_mfa_fatigue,
    "R-006": rule_suspicious_process_chain,
    "R-007": rule_build_secret_exfil,
}


def evaluate_all(events: list[dict]) -> list[dict]:
    """Run every rule; findings sorted by severity then time."""
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out = []
    for rule_id, _, _, _ in RULES:
        out.extend(_EVALUATORS[rule_id](events))
    return sorted(out, key=lambda f: (rank[f["severity"]], f["ts"]))


def dedupe(findings: list[dict]) -> list[dict]:
    """Keep the first finding per finding_id (same rule/actor/asset/hour)."""
    seen: set[str] = set()
    out = []
    for f in findings:
        if f["finding_id"] in seen:
            continue
        seen.add(f["finding_id"])
        out.append(f)
    return out
