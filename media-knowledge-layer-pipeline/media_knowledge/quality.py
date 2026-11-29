"""Data quality, traceability, access controls, and freshness.

Checks run over the staged tables after ingest + events:
- required fields present, no duplicate title_ids;
- rights windows valid (start < end) and titles referenced exist;
- freshness: every staged row ingested within the freshness window;
- access control: financial_terms are masked unless the caller role is
  "rights-admin" — the check is enforced here, not left to callers.
"""

from datetime import datetime

FRESHNESS_HOURS = 24
AS_OF = "2026-11-29T08:30:00"


def _parse(ts):
    return datetime.fromisoformat(ts)


def check_quality(titles, rights):
    """Return a list of {check, status, detail} rows; status is pass/fail."""
    rows = []
    ids = [t["title_id"] for t in titles]
    rows.append({"check": "no duplicate title_ids",
                 "status": "pass" if len(ids) == len(set(ids)) else "fail",
                 "detail": f"{len(ids)} titles, {len(set(ids))} unique"})
    missing = [t["title_id"] for t in titles
               if not all(t.get(f) for f in ("title", "kind", "genre", "year", "studio", "synopsis"))]
    rows.append({"check": "required title fields present",
                 "status": "pass" if not missing else "fail",
                 "detail": f"missing in: {missing}" if missing else "all titles complete"})
    bad_windows = [r["contract_id"] for r in rights if r["window_start"] >= r["window_end"]]
    rows.append({"check": "rights windows valid (start < end)",
                 "status": "pass" if not bad_windows else "fail",
                 "detail": f"invalid contracts: {bad_windows}" if bad_windows else "all windows valid"})
    title_ids = set(ids)
    orphan = [r["contract_id"] for r in rights if r["title_id"] not in title_ids]
    rows.append({"check": "rights reference known titles",
                 "status": "pass" if not orphan else "fail",
                 "detail": f"orphan contracts: {orphan}" if orphan else "all contracts linked"})
    stale = [t["title_id"] for t in titles
             if (_parse(AS_OF) - _parse(t["lineage"]["ingested_at"])).total_seconds() > FRESHNESS_HOURS * 3600]
    rows.append({"check": f"freshness: ingested within {FRESHNESS_HOURS}h of {AS_OF}",
                 "status": "pass" if not stale else "fail",
                 "detail": f"stale titles: {stale}" if stale else "all rows fresh"})
    return rows


def mask_rights(rights, role):
    """Return rights rows with financial_terms masked unless role is rights-admin."""
    out = []
    for r in rights:
        row = dict(r)
        if role != "rights-admin":
            row["financial_terms"] = "*** masked: rights-admin only ***"
        out.append(row)
    return out


def lineage_report(titles, rights):
    """Traceability: every staged row and where it came from."""
    return ([{"entity": "title", "id": t["title_id"], "source": t["lineage"]["source"],
              "ingested_at": t["lineage"]["ingested_at"]} for t in titles]
            + [{"entity": "rights", "id": r["contract_id"], "source": r["lineage"]["source"],
                "ingested_at": r["lineage"]["ingested_at"]} for r in rights])
