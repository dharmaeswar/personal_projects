"""Analyst-facing report: what the pipeline found, in plain text and JSON."""

import json

from . import store


def analyst_summary(conn):
    summary = store.counts(conn)
    campaigns = store.list_campaigns(conn)
    top = store.list_indicators(conn, min_confidence=70)
    quarantined = [dict(r) for r in conn.execute(
        "SELECT feed_id, raw_value, reason FROM quarantine ORDER BY id")]
    return {
        "indicators": summary["indicators"],
        "sightings": summary["sightings"],
        "quarantined": summary["quarantined"],
        "ttp_links": summary["ttp_links"],
        "campaigns": campaigns,
        "high_confidence_indicators": [
            {"value": i["value"], "kind": i["kind"], "confidence": i["confidence"],
             "campaign": i["campaign"], "feeds": i["feed_count"]} for i in top
        ],
        "quarantine": quarantined,
    }


def render_text(summary):
    lines = [
        "Threat Intelligence IOC Pipeline — analyst summary",
        f"Indicators stored: {summary['indicators']} "
        f"({summary['sightings']} sightings, {summary['quarantined']} quarantined)",
        f"TTP links: {summary['ttp_links']}",
        "",
        "Campaigns:",
    ]
    for campaign in summary["campaigns"]:
        lines.append(
            f"  - {campaign['campaign']}: {campaign['indicator_count']} indicators,"
            f" max confidence {campaign['max_confidence']}, first seen {campaign['first_seen']}"
        )
    lines.append("")
    lines.append("High-confidence indicators (>= 70):")
    for item in summary["high_confidence_indicators"]:
        lines.append(
            f"  - [{item['kind']}] {item['value']} — confidence {item['confidence']},"
            f" {item['feeds']} feed(s), campaign {item['campaign']}"
        )
    if summary["quarantine"]:
        lines.append("")
        lines.append("Quarantined (invalid, not stored):")
        for item in summary["quarantine"]:
            lines.append(f"  - {item['feed_id']}: {item['raw_value']!r} — {item['reason']}")
    return "\n".join(lines)


def render_json(summary):
    return json.dumps(summary, indent=2)
