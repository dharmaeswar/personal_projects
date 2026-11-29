"""ETL/ELT ingestion: relational + real-time sources into staged, trusted tables.

Every staged row carries lineage (source, ingested_at) so any value can be
traced back to where it came from. Bad rows are quarantined with a reason,
never dropped silently.
"""

import copy
from datetime import datetime

from . import data

INGESTED_AT = "2026-11-29T08:30:00"

REQUIRED_TITLE_FIELDS = ["title_id", "title", "kind", "genre", "year", "studio", "synopsis"]
REQUIRED_RIGHTS_FIELDS = ["contract_id", "title_id", "territory", "rights_type",
                          "window_start", "window_end"]


def _lineage(source):
    return {"source": source, "ingested_at": INGESTED_AT}


def ingest_titles(raw=None):
    """Clean and stage title rows. Returns (staged, quarantined)."""
    raw = data.TITLES if raw is None else raw
    staged, quarantined = [], []
    for row in raw:
        missing = [f for f in REQUIRED_TITLE_FIELDS if not row.get(f)]
        if missing:
            quarantined.append({"row": row, "reason": f"missing fields: {', '.join(missing)}"})
            continue
        clean = {f: row[f] for f in REQUIRED_TITLE_FIELDS}
        clean["title_norm"] = row["title"].strip().lower()
        clean["lineage"] = _lineage("catalog_db.titles")
        staged.append(clean)
    return staged, quarantined


def ingest_rights(raw=None):
    """Clean and stage rights-contract rows. Returns (staged, quarantined)."""
    raw = data.RIGHTS if raw is None else raw
    staged, quarantined = [], []
    for row in raw:
        missing = [f for f in REQUIRED_RIGHTS_FIELDS if not row.get(f)]
        if missing:
            quarantined.append({"row": row, "reason": f"missing fields: {', '.join(missing)}"})
            continue
        clean = {f: row[f] for f in REQUIRED_RIGHTS_FIELDS}
        clean["financial_terms"] = row.get("financial_terms", "")
        clean["lineage"] = _lineage("rights_db.contracts")
        staged.append(clean)
    return staged, quarantined


def apply_events(titles, rights, credits, events=None):
    """Apply the real-time event feed on top of the staged tables.

    Returns (titles, rights, credits, applied, quarantined). Each applied
    event is recorded with its event_id for traceability.
    """
    events = data.EVENTS if events is None else events
    titles = copy.deepcopy(titles)
    rights = copy.deepcopy(rights)
    credits = list(credits)
    by_id = {t["title_id"]: t for t in titles}
    by_contract = {r["contract_id"]: r for r in rights}
    applied, quarantined = [], []
    for ev in events:
        tid = ev["title_id"]
        if ev["event_type"] == "title_update":
            if tid not in by_id:
                quarantined.append({"event": ev, "reason": f"unknown title_id {tid}"})
                continue
            by_id[tid].update(ev["payload"])
            by_id[tid]["lineage"] = _lineage(f"event_feed:{ev['event_id']}")
            applied.append(ev["event_id"])
        elif ev["event_type"] == "rights_extension":
            contract = by_contract.get(ev["payload"].get("contract_id"))
            if contract is None:
                quarantined.append({"event": ev, "reason": "unknown contract_id"})
                continue
            contract["window_end"] = ev["payload"]["window_end"]
            contract["lineage"] = _lineage(f"event_feed:{ev['event_id']}")
            applied.append(ev["event_id"])
        elif ev["event_type"] == "credit_add":
            if tid not in by_id:
                quarantined.append({"event": ev, "reason": f"unknown title_id {tid}"})
                continue
            credit = (tid, ev["payload"]["person_id"], ev["payload"]["role"])
            if credit not in credits:
                credits.append(credit)
            applied.append(ev["event_id"])
        else:
            quarantined.append({"event": ev, "reason": f"unknown event_type {ev['event_type']}"})
    return titles, rights, credits, applied, quarantined


def load_all():
    """Full batch load: titles + rights + credits. Returns a dict of staged tables."""
    titles, q_titles = ingest_titles()
    rights, q_rights = ingest_rights()
    return {
        "titles": titles,
        "rights": rights,
        "credits": list(data.CREDITS),
        "talent_a": copy.deepcopy(data.TALENT_A),
        "talent_b": copy.deepcopy(data.TALENT_B),
        "quarantined": q_titles + q_rights,
    }
