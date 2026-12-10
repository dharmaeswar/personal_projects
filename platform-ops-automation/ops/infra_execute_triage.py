"""Infra Execute request triage (added Dec 10, 2026).

Models the first-line infrastructure-support workflow: requests arrive
from Slack, Jira and office hours; each is classified, scored for
severity and scope, then either resolved end to end (well-scoped) or
escalated with a clear, reproducible hand-off. Recurring requests are
detected and turned into automation / runbook candidates so the same
interrupt stops coming back -- toil reduction measured in minutes.

All data is synthetic and local. No Slack, Jira, Kubernetes, Terraform,
Argo CD, CircleCI or cloud account is contacted, and no production
support-rotation experience is claimed. Go, ClickHouse and CircleCI
are not used or claimed here; automation is Python/Bash-shaped.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

CATEGORY_KEYWORDS = {
    "kubernetes": ("pod", "kubernetes", "k8s", "namespace", "deployment",
                   "crashloop", "oomkill", "helm", "ingress"),
    "terraform-iac": ("terraform", "state lock", "plan", "apply",
                      "infrastructure as code", "iac", "module"),
    "ci-cd": ("pipeline", "ci", "cd", "build", "github actions",
              "argocd", "argo", "rollout", "deploy failed"),
    "cloud": ("aws", "gcp", "azure", "eks", "gke", "aks", "quota",
              "vpc", "s3", "bucket"),
    "database": ("postgres", "postgresql", "database", "db ", "query",
                 "connection pool", "replica lag"),
    "access": ("access", "permission", "rbac", "iam", "role binding",
               "token", "secret", "vault"),
    "observability": ("alert", "dashboard", "logs", "metrics", "trace",
                      "datadog", "monitor", "slo"),
}
SEVERITY_KEYWORDS = {
    "sev1": ("outage", "down", "production incident", "customer impact",
             "data loss"),
    "sev2": ("degraded", "failing", "blocked release", "error rate"),
    "sev3": ("slow", "intermittent", "warning", "flaky"),
}
# Categories a first-line engineer can usually close end to end when the
# request names one concrete resource; anything else escalates.
WELL_SCOPED_CATEGORIES = {"access", "observability", "ci-cd", "kubernetes"}


@dataclass
class InfraRequest:
    request_id: str
    channel: str            # slack | jira | office-hours
    requester_team: str
    summary: str
    minutes_spent: int = 0
    repro_steps: list = field(default_factory=list)
    logs_checked: list = field(default_factory=list)
    attempted: list = field(default_factory=list)

    @property
    def signature(self) -> str:
        """Normalized signature so repeats of the same ask group together."""
        words = re.findall(r"[a-z]+", self.summary.lower())
        stop = {"the", "a", "an", "is", "in", "on", "for", "to", "of",
                "please", "help", "again", "still"}
        return " ".join(sorted({w for w in words if w not in stop}))


def classify(request: InfraRequest) -> str:
    text = f" {request.summary.lower()} "
    best, best_hits = "general", 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best, best_hits = category, hits
    return best


def severity(request: InfraRequest) -> str:
    text = request.summary.lower()
    for sev in ("sev1", "sev2", "sev3"):
        if any(kw in text for kw in SEVERITY_KEYWORDS[sev]):
            return sev
    return "sev4"


def is_well_scoped(request: InfraRequest) -> bool:
    """Well-scoped = known category, not sev1, and a repro is supplied."""
    return (classify(request) in WELL_SCOPED_CATEGORIES
            and severity(request) != "sev1"
            and bool(request.repro_steps))


def triage_queue(requests: list[InfraRequest]) -> list[dict]:
    """Order the interrupt queue: severity first, then oldest channel mix
    is preserved by input order within a severity."""
    order = {"sev1": 0, "sev2": 1, "sev3": 2, "sev4": 3}
    rows = []
    for req in requests:
        sev, cat = severity(req), classify(req)
        action = "resolve" if is_well_scoped(req) else "escalate"
        rows.append({"request_id": req.request_id, "channel": req.channel,
                     "team": req.requester_team, "category": cat,
                     "severity": sev, "action": action,
                     "summary": req.summary})
    rows.sort(key=lambda r: order[r["severity"]])  # stable within severity
    return rows


def escalation_handoff(request: InfraRequest) -> str:
    """A reproducible hand-off: what, category/severity, repro, evidence."""
    lines = [
        f"ESCALATION {request.request_id} [{severity(request)}/"
        f"{classify(request)}] via {request.channel} "
        f"from {request.requester_team}",
        f"Summary: {request.summary}",
        "Reproduce:",
    ]
    lines += [f"  {i}. {s}" for i, s in enumerate(request.repro_steps, 1)] \
        or ["  (no repro supplied -- ask requester before escalating)"]
    lines.append("Logs/config checked: "
                 + (", ".join(request.logs_checked) or "none yet"))
    lines.append("Already attempted: "
                 + (", ".join(request.attempted) or "nothing yet"))
    return "\n".join(lines)


def recurring_patterns(requests: list[InfraRequest],
                       min_count: int = 3) -> list[dict]:
    """Groups seen >= min_count times become automation candidates, with
    the toil they cost (minutes) so the biggest win is built first."""
    groups: dict[str, list[InfraRequest]] = {}
    for req in requests:
        groups.setdefault(req.signature, []).append(req)
    out = []
    for sig, group in groups.items():
        if len(group) >= min_count:
            toil = sum(r.minutes_spent for r in group)
            out.append({"signature": sig, "category": classify(group[0]),
                        "count": len(group), "toil_minutes": toil,
                        "example": group[0].summary,
                        "action": "automate + runbook entry"})
    out.sort(key=lambda r: -r["toil_minutes"])
    return out


def runbook_entry(pattern: dict) -> str:
    """Document a recurring how-to once so it can be answered by link."""
    return (f"## {pattern['example']}\n"
            f"- Category: {pattern['category']} | seen {pattern['count']}x "
            f"| toil {pattern['toil_minutes']} min\n"
            f"- Self-service: follow the linked automation; escalate with "
            f"repro steps + logs checked if it fails.\n")


def toil_report(requests: list[InfraRequest]) -> dict:
    queue = triage_queue(requests)
    patterns = recurring_patterns(requests)
    return {
        "total_requests": len(requests),
        "resolve_first_line": sum(1 for r in queue if r["action"] == "resolve"),
        "escalate": sum(1 for r in queue if r["action"] == "escalate"),
        "by_category": dict(Counter(r["category"] for r in queue)),
        "by_channel": dict(Counter(r["channel"] for r in queue)),
        "toil_minutes": sum(r.minutes_spent for r in requests),
        "automation_candidates": patterns,
        "recoverable_minutes": sum(p["toil_minutes"] for p in patterns),
    }


def demo_requests() -> list[InfraRequest]:
    reqs = [
        InfraRequest("REQ-1", "slack", "product", "Production outage: "
                     "kubernetes pods crashloop in namespace checkout",
                     45, ["kubectl get pods -n checkout"], ["pod logs"]),
        InfraRequest("REQ-2", "jira", "security", "Grant access: RBAC "
                     "role binding for namespace staging", 15,
                     ["open access request form"], ["rbac audit log"]),
        InfraRequest("REQ-3", "office-hours", "solutions",
                     "Terraform plan failing on state lock", 30,
                     ["terraform plan"], ["state backend logs"],
                     ["retried plan once"]),
    ]
    for i in range(4, 8):  # the same interrupt, four times
        reqs.append(InfraRequest(
            f"REQ-{i}", "slack", "product",
            "CI pipeline build failing on github actions cache", 20,
            ["rerun failed workflow"], ["workflow run logs"]))
    return reqs


if __name__ == "__main__":
    demo = demo_requests()
    for row in triage_queue(demo):
        print(row["severity"], row["category"], row["action"],
              row["request_id"], "-", row["summary"])
    print()
    print(escalation_handoff(demo[0]))
    print()
    report = toil_report(demo)
    print({k: v for k, v in report.items()
           if k != "automation_candidates"})
    for pattern in report["automation_candidates"]:
        print(runbook_entry(pattern))
