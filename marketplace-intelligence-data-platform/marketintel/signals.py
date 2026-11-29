"""Strategic-intelligence signal scanning for the marketplace-intelligence platform.

This module is the analyst-facing half of the platform: it turns a stream of
external signals (VC funding, analyst reports, tech-community chatter,
competitor news, filings/disclosures, regulatory notes) into triaged
intelligence for AI, Data & Analytics strategy — the same job a Strategic
Intelligence analyst does: distinguish signal from noise, route the
high-priority findings to technical and strategy teams, publish regular
updates, and write short briefs and longer deep dives.

All signals in the seeded feed are synthetic and fictional (invented
companies, dates and headlines). No real company, funding round, filing or
analyst report is represented, and no live LLM is called: scoring is a
transparent weighted sum, so every routing decision can be reproduced from
the three input ratings. The same triage output plugs back into the
pipeline: routed signals convert to ``RawRecord`` rows (see
``signals_to_raw_records``) and flow through the mapper, contract and
quality stages like any other external source.
"""

from __future__ import annotations

from dataclasses import dataclass


SIGNAL_KINDS = (
    "vc_funding",
    "analyst_report",
    "tech_chatter",
    "competitor_news",
    "filing_disclosure",
    "regulatory",
)

TOPICS = ("AI", "Data", "Analytics", "Insurance")

# score = 0.4 * relevance + 0.3 * novelty + 0.3 * reliability.
# Relevance carries the most weight because an on-strategy signal from a
# mediocre source still matters; novelty and reliability break ties.
WEIGHTS = (0.4, 0.3, 0.3)

ROUTE_AT = 0.70  # score >= this goes to technical / strategy teams
WATCH_AT = 0.45  # score >= this (and < ROUTE_AT) goes on the watchlist


@dataclass(frozen=True)
class Signal:
    """One external signal. Ratings are 0..1, judged by the analyst.

    relevance: how on-strategy the signal is for AI / Data / Analytics.
    novelty: how new the information is (not already known / covered).
    reliability: how trustworthy the source is for this kind of signal.
    """

    id: str
    date: str  # YYYY-MM-DD
    kind: str  # one of SIGNAL_KINDS
    source: str
    company: str
    topic: str  # one of TOPICS
    headline: str
    summary: str
    relevance: float
    novelty: float
    reliability: float


def score_signal(signal, weights=WEIGHTS):
    """Weighted signal score in 0..1. Deterministic; no hidden inputs."""
    w_rel, w_nov, w_rel2 = weights
    score = w_rel * signal.relevance + w_nov * signal.novelty + w_rel2 * signal.reliability
    return round(min(1.0, max(0.0, score)), 3)


def triage_signals(signals, route_at=ROUTE_AT, watch_at=WATCH_AT):
    """Split signals into routed / watchlist / noise, each ranked by score.

    Routed signals go to technical and strategy teams for deeper assessment;
    watchlist signals stay in the regular update; noise is logged and dropped
    from the brief so it never reaches a decision-maker as if it mattered.
    """
    routed, watch, noise = [], [], []
    for signal in signals:
        scored = (score_signal(signal), signal)
        if scored[0] >= route_at:
            routed.append(scored)
        elif scored[0] >= watch_at:
            watch.append(scored)
        else:
            noise.append(scored)
    ranked = lambda rows: [s for _, s in sorted(rows, key=lambda r: (-r[0], r[1].date))]
    return {"routed": ranked(routed), "watchlist": ranked(watch), "noise": ranked(noise)}


def weekly_brief(signals, week_label):
    """Regular market update: counts by kind and topic plus the top signals.

    The brief is what the team reads every week: the pulse of the AI, Data &
    Analytics environment, not a dump of everything scanned.
    """
    triage = triage_signals(signals)
    by_kind = {kind: 0 for kind in SIGNAL_KINDS}
    by_topic = {topic: 0 for topic in TOPICS}
    for signal in signals:
        by_kind[signal.kind] = by_kind.get(signal.kind, 0) + 1
        by_topic[signal.topic] = by_topic.get(signal.topic, 0) + 1
    top = triage["routed"][:5] or triage["watchlist"][:5]
    return {
        "week": week_label,
        "scanned": len(signals),
        "routed": len(triage["routed"]),
        "watchlist": len(triage["watchlist"]),
        "noise": len(triage["noise"]),
        "by_kind": {k: v for k, v in by_kind.items() if v},
        "by_topic": {k: v for k, v in by_topic.items() if v},
        "top_signals": [
            {
                "id": s.id,
                "date": s.date,
                "kind": s.kind,
                "company": s.company,
                "topic": s.topic,
                "headline": s.headline,
                "score": score_signal(s),
            }
            for s in top
        ],
        "pulse": (
            f"{len(triage['routed'])} of {len(signals)} signals routed to "
            f"strategy teams; {len(triage['noise'])} filtered as noise."
            if signals
            else "No signals scanned this week."
        ),
    }


def deep_dive(signals, company=None, topic=None):
    """Longer-form assessment of one company or one topic.

    Returns the matching signals as a dated timeline, the three strongest
    findings, the implications that follow from the kinds of signals seen,
    and the open questions the assessment cannot answer from the feed alone.
    A deep dive never invents an implication: each one names the signal kind
    it comes from, and anything unanswered is listed as an open question.
    """
    if company is None and topic is None:
        raise ValueError("deep_dive needs a company or a topic")
    matched = [
        s
        for s in signals
        if (company is None or s.company == company)
        and (topic is None or s.topic == topic)
    ]
    matched.sort(key=lambda s: (s.date, s.id))
    kinds = sorted({s.kind for s in matched})
    findings = sorted(matched, key=lambda s: (-score_signal(s), s.date))[:3]
    implications = []
    if "vc_funding" in kinds:
        implications.append(
            "Funding momentum: capital is flowing into this space — check "
            "whether the funded capability overlaps our roadmap."
        )
    if "competitor_news" in kinds:
        implications.append(
            "Competitive move: a peer is acting in this space — assess "
            "whether it changes our positioning or timing."
        )
    if "filing_disclosure" in kinds:
        implications.append(
            "Disclosure signal: a filing names this area — read the filing "
            "itself before treating the headline as fact."
        )
    if "regulatory" in kinds:
        implications.append(
            "Regulatory watch: a rule or consultation touches this area — "
            "flag it to compliance before any build decision."
        )
    if "analyst_report" in kinds:
        implications.append(
            "Analyst view: third-party research covers this area — compare "
            "its assumptions with our own data before citing it."
        )
    if "tech_chatter" in kinds:
        implications.append(
            "Community signal: practitioners are discussing this — useful "
            "for spotting tools early, weak evidence on its own."
        )
    return {
        "company": company,
        "topic": topic,
        "signals": len(matched),
        "timeline": [
            {"date": s.date, "kind": s.kind, "source": s.source, "headline": s.headline}
            for s in matched
        ],
        "key_findings": [
            {"id": s.id, "headline": s.headline, "score": score_signal(s)}
            for s in findings
        ],
        "implications": implications,
        "open_questions": [
            "What is the funded / acting company's actual product maturity?",
            "Does this change any in-flight initiative's priority or timing?",
            "Which third-party source should we track continuously for this space?",
        ]
        if matched
        else ["No signals found — widen the source list before concluding."],
    }


def scan_coverage(signals):
    """Breadth, depth and efficiency of the scan: what was covered, what routed."""
    kinds = sorted({s.kind for s in signals})
    sources = sorted({s.source for s in signals})
    topics = sorted({s.topic for s in signals})
    triage = triage_signals(signals)
    return {
        "signals_scanned": len(signals),
        "kinds_covered": len(kinds),
        "kinds_total": len(SIGNAL_KINDS),
        "kinds_missing": [k for k in SIGNAL_KINDS if k not in kinds],
        "sources": sources,
        "topics_covered": topics,
        "routed": len(triage["routed"]),
        "routed_share": round(len(triage["routed"]) / len(signals), 3) if signals else 0.0,
        "noise_share": round(len(triage["noise"]) / len(signals), 3) if signals else 0.0,
    }


def signals_to_raw_records(signals, schema_version="v1"):
    """Convert routed signals to RawRecord rows for the pipeline stages.

    The mapper, contract and quality stages then treat triaged intelligence
    like any other external source, so routed findings land in the warehouse
    with source and schema version attached instead of living in a side file.
    """
    from .sources import RawRecord

    return [
        RawRecord(
            source=f"intel-scan:{s.source}",
            schema_version=schema_version,
            payload={
                "signal_id": s.id,
                "date": s.date,
                "kind": s.kind,
                "company": s.company,
                "topic": s.topic,
                "headline": s.headline,
                "score": score_signal(s),
            },
        )
        for s in signals
    ]


def seed_signals():
    """Seeded fictional signal feed: 14 signals, Nov 2026, AI/Data/Analytics.

    Companies are invented (Harborline Mutual, Northgate Insurance Group,
    Beacon Analytics, Helix Software Group, Cascade Underwriting). Nothing
    here describes a real funding round, filing, report or company.
    """
    raw = [
        ("SIG-01", "2026-11-02", "vc_funding", "VentureBeat-style wire", "Beacon Analytics", "AI",
         "Beacon Analytics raises Series B for insurance claims copilots",
         "Fictional $40M round for an AI copilot that drafts claim summaries.", 0.95, 0.8, 0.85),
        ("SIG-02", "2026-11-03", "analyst_report", "Industry analyst note", "Harborline Mutual", "Data",
         "Analyst: carriers modernising data platforms fastest in P&C",
         "Fictional note ranking P&C data-platform spend; Harborline named.", 0.85, 0.6, 0.9),
        ("SIG-03", "2026-11-04", "tech_chatter", "Engineering blog roundup", "Helix Software Group", "AI",
         "Open-source eval harness for LLM agents gains traction",
         "Fictional post: teams sharing agent-evaluation harnesses.", 0.7, 0.75, 0.5),
        ("SIG-04", "2026-11-05", "competitor_news", "Trade press", "Northgate Insurance Group", "Analytics",
         "Northgate launches real-time catastrophe dashboard for brokers",
         "Fictional launch: broker-facing dashboard over storm exposure.", 0.9, 0.7, 0.8),
        ("SIG-05", "2026-11-06", "filing_disclosure", "Regulatory filing feed", "Harborline Mutual", "Data",
         "Harborline filing names data-quality programme in risk section",
         "Fictional 10-K style excerpt naming a data-quality programme.", 0.8, 0.5, 0.95),
        ("SIG-06", "2026-11-09", "regulatory", "Regulator consultation", "Cascade Underwriting", "Insurance",
         "Consultation opens on AI model governance for underwriters",
         "Fictional consultation on documenting underwriting models.", 0.9, 0.65, 0.95),
        ("SIG-07", "2026-11-10", "vc_funding", "Funding database", "Cascade Underwriting", "Analytics",
         "Cascade Underwriting raises seed for parametric cover pricing",
         "Fictional seed round for parametric weather-cover pricing.", 0.85, 0.7, 0.75),
        ("SIG-08", "2026-11-11", "tech_chatter", "Community forum", "Beacon Analytics", "Data",
         "Thread: which feature store do small insurers actually run?",
         "Fictional thread comparing feature-store options for small teams.", 0.4, 0.6, 0.35),
        ("SIG-09", "2026-11-12", "analyst_report", "Industry analyst note", "Northgate Insurance Group", "AI",
         "Analyst: agentic underwriting pilots move from demo to production",
         "Fictional note on agentic workflows reaching production pilots.", 0.9, 0.8, 0.85),
        ("SIG-10", "2026-11-13", "competitor_news", "Trade press", "Beacon Analytics", "AI",
         "Beacon ships voice intake for first-notice-of-loss calls",
         "Fictional launch: voice AI taking first-notice-of-loss calls.", 0.85, 0.75, 0.8),
        ("SIG-11", "2026-11-16", "filing_disclosure", "Regulatory filing feed", "Northgate Insurance Group", "Analytics",
         "Northgate filing discloses analytics hiring and platform spend",
         "Fictional disclosure of analytics headcount and platform spend.", 0.75, 0.55, 0.95),
        ("SIG-12", "2026-11-17", "tech_chatter", "Social thread", "Helix Software Group", "AI",
         "Viral thread claims a new model beats all benchmarks",
         "Fictional hype thread with no reproducible benchmark attached.", 0.3, 0.9, 0.2),
        ("SIG-13", "2026-11-18", "regulatory", "Regulator bulletin", "Harborline Mutual", "Insurance",
         "Bulletin reminds carriers on third-party model validation",
         "Fictional bulletin on validating vendor and third-party models.", 0.8, 0.5, 0.95),
        ("SIG-14", "2026-11-19", "vc_funding", "Funding database", "Helix Software Group", "Data",
         "Helix raises growth round to build an insurance data exchange",
         "Fictional growth round for an insurance data-exchange product.", 0.9, 0.7, 0.8),
    ]
    return [Signal(*row) for row in raw]


def run_scan(week_label="2026-W47"):
    """Run the full scan on the seeded feed and return the report dict."""
    signals = seed_signals()
    triage = triage_signals(signals)
    return {
        "week": week_label,
        "brief": weekly_brief(signals, week_label),
        "coverage": scan_coverage(signals),
        "routed_ids": [s.id for s in triage["routed"]],
        "watchlist_ids": [s.id for s in triage["watchlist"]],
        "noise_ids": [s.id for s in triage["noise"]],
        "deep_dive_beacon_ai": deep_dive(signals, company="Beacon Analytics", topic="AI"),
    }
