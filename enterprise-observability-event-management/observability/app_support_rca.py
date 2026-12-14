"""Application-support root-cause analysis over multi-tier telemetry.

Added Dec 14, 2026 for an Application Support Engineer style role:
supporting multi-tier applications and APIs (web / API / database),
reading logs and telemetry across tiers, and using AI-assisted
analysis to draft a root-cause finding for a human to approve.

Honest scope: plain Python over synthetic, seeded log records. This
is not Dynatrace, Splunk, Grafana, Azure Application Insights or
ServiceNow, calls no vendor API, and claims no production
application-support, on-call or healthcare experience. The "AI"
draft is a deterministic, extractive stand-in: it ranks candidate
causes from measured evidence (first-failure order, error-rate lift
against baseline, downstream tiers affected) and cannot be filed
until a named human approves it.
"""
import random
from dataclasses import dataclass, field

TIERS = ("web", "api", "db")
# Downstream tiers a failure in each tier can drag with it.
DOWNSTREAM = {"db": ("api", "web"), "api": ("web",), "web": ()}


@dataclass(frozen=True)
class TierLog:
    minute: int          # minutes since window start
    tier: str            # web / api / db
    service: str
    level: str           # INFO / WARN / ERROR
    message: str
    trace_id: str = ""
    latency_ms: float = 0.0


def generate_synthetic_incident(seed=42, minutes=240,
                                db_failure_start=100):
    """Seeded multi-tier incident: the database tier fails first.

    From ``db_failure_start`` the db service logs connection-pool
    exhaustion; the api tier starts timing out a few minutes later
    and the web tier returns upstream errors after that, so the
    loudest tier (web) is not the root cause (db). Baseline traffic
    on every tier carries a small, steady error rate.
    """
    rng = random.Random(seed)
    logs = []
    services = {"web": "member-web", "api": "member-api",
                "db": "member-db"}
    for minute in range(minutes):
        for tier, service in services.items():
            for i in range(4):
                trace = f"tr-{minute}-{i}"
                level, message, latency = "INFO", "request ok", \
                    rng.uniform(20, 120)
                if rng.random() < 0.01:
                    level, message = "ERROR", "transient upstream reset"
                if tier == "db" and minute >= db_failure_start:
                    if rng.random() < 0.8:
                        level = "ERROR"
                        message = "connection pool exhausted: wait queue full"
                        latency = rng.uniform(2000, 5000)
                elif tier == "api" and minute >= db_failure_start + 3:
                    if rng.random() < 0.6:
                        level = "ERROR"
                        message = "db call timed out after 3000ms"
                        latency = rng.uniform(3000, 4000)
                elif tier == "web" and minute >= db_failure_start + 5:
                    if rng.random() < 0.5:
                        level = "ERROR"
                        message = "upstream api returned 503"
                        latency = rng.uniform(3000, 4500)
                logs.append(TierLog(minute, tier, service, level,
                                    message, trace, round(latency, 1)))
    return logs


def correlate_by_trace(logs):
    """Group records by trace id; traces seen on >1 tier link tiers."""
    traces = {}
    for rec in logs:
        if rec.trace_id:
            traces.setdefault(rec.trace_id, []).append(rec)
    return traces


def tier_error_rates(logs, start, end):
    """Error share per tier inside [start, end]; empty tier -> 0.0."""
    rates = {}
    for tier in TIERS:
        window = [r for r in logs
                  if r.tier == tier and start <= r.minute <= end]
        rates[tier] = (sum(1 for r in window if r.level == "ERROR")
                       / len(window)) if window else 0.0
    return rates


def first_error_minute(logs, tier, since=0):
    """First ERROR minute for a tier at/after ``since`` (None if none)."""
    hits = [r.minute for r in logs
            if r.tier == tier and r.level == "ERROR"
            and r.minute >= since]
    return min(hits) if hits else None


def rank_root_causes(logs, incident_start, baseline_minutes=60):
    """Rank tiers as root-cause candidates from measured evidence.

    Score rewards: failing first, a large error-rate lift against
    the pre-incident baseline, and having downstream tiers that
    also degraded. Every candidate carries its evidence so a human
    reviewer can check the ranking instead of trusting it.
    """
    end = max((r.minute for r in logs), default=incident_start)
    baseline = tier_error_rates(
        logs, max(0, incident_start - baseline_minutes),
        incident_start - 1)
    incident = tier_error_rates(logs, incident_start, end)
    firsts = {t: first_error_minute(logs, t, incident_start)
              for t in TIERS}
    earliest = min((m for m in firsts.values() if m is not None),
                   default=None)
    ranked = []
    for tier in TIERS:
        lift = incident[tier] - baseline[tier]
        downstream_hit = [t for t in DOWNSTREAM[tier]
                          if incident[t] - baseline[t] > 0.1]
        score = round(lift, 4)
        if earliest is not None and firsts[tier] == earliest:
            score += 0.5
        score += 0.25 * len(downstream_hit)
        evidence = [
            f"error rate {baseline[tier]:.1%} baseline -> "
            f"{incident[tier]:.1%} in incident window",
            f"first error at minute {firsts[tier]}"
            if firsts[tier] is not None else "no errors in window",
            f"downstream tiers degraded: "
            f"{', '.join(downstream_hit) or 'none'}",
        ]
        ranked.append({"tier": tier, "score": round(score, 4),
                       "error_lift": round(lift, 4),
                       "first_error_minute": firsts[tier],
                       "evidence": evidence})
    ranked.sort(key=lambda c: (-c["score"], c["tier"]))
    return ranked


@dataclass
class RcaDraft:
    title: str
    suspected_tier: str
    confidence: str            # high / medium / low
    evidence: list = field(default_factory=list)
    recommended_checks: list = field(default_factory=list)
    status: str = "draft"      # draft -> approved (human gate)
    approved_by: str = ""

    def approve(self, reviewer):
        if not reviewer:
            raise ValueError("a named human reviewer is required")
        self.status = "approved"
        self.approved_by = reviewer
        return self


_CHECKS = {
    "db": ["check connection-pool size and wait queue on the db tier",
           "look for long-running queries holding connections",
           "verify db CPU, locks and recent schema or config changes"],
    "api": ["check api thread pool and downstream timeout settings",
            "review the latest api deploy and config change",
            "verify api instance health and restart history"],
    "web": ["check web tier upstream routing and load-balancer health",
            "review the latest web deploy and static-asset change",
            "verify TLS and gateway error logs for the window"],
}


def ai_rca_draft(logs, incident_start):
    """Deterministic AI-style RCA draft; never self-approves."""
    ranked = rank_root_causes(logs, incident_start)
    top, runner_up = ranked[0], ranked[1]
    margin = top["score"] - runner_up["score"]
    confidence = ("high" if margin >= 0.5 else
                  "medium" if margin >= 0.2 else "low")
    return RcaDraft(
        title=f"Suspected {top['tier']}-tier root cause for incident "
              f"starting minute {incident_start}",
        suspected_tier=top["tier"],
        confidence=confidence,
        evidence=top["evidence"] + [
            f"runner-up tier {runner_up['tier']} scored "
            f"{runner_up['score']} vs {top['score']}"],
        recommended_checks=list(_CHECKS[top["tier"]]),
    )


def ticket_draft(draft, assignment_group="application-support"):
    """Incident-ticket fields from an APPROVED draft only.

    Field names mirror common ITSM ticket shapes; no ticketing
    system is called and no ServiceNow experience is claimed.
    """
    if draft.status != "approved":
        raise ValueError("RCA draft must be human-approved before "
                         "a ticket draft can be filed")
    priority = {"high": "2 - High", "medium": "3 - Moderate",
                "low": "4 - Low"}[draft.confidence]
    return {
        "short_description": draft.title,
        "category": "software",
        "subcategory": "application support",
        "priority": priority,
        "assignment_group": assignment_group,
        "work_notes": "Evidence: " + "; ".join(draft.evidence)
                      + f" | Approved by {draft.approved_by}",
        "state": "draft - not filed",
    }
