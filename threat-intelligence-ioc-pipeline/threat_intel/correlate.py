"""Feed ingestion, correlation and confidence scoring.

Ingestion normalizes every record, quarantines anything invalid, dedupes
across feeds by fingerprint, and links TTPs. Correlation then boosts an
indicator's confidence when independent feeds agree on it: each extra
feed adds weight, capped so no indicator can reach 100 on corroboration
alone.
"""

from . import feeds as feed_data
from . import normalize, store, ttp

CORROBORATION_BONUS_PER_FEED = 8
CORROBORATION_CAP = 95


def ingest(conn, feed_list=None):
    """Ingest all feeds into the store. Returns a summary dict."""
    feed_list = feed_list if feed_list is not None else feed_data.FEEDS
    ingested = 0
    quarantined = 0
    for feed in feed_list:
        store.upsert_feed(conn, feed)
        for record in feed["records"]:
            value, kind, error = normalize.normalize(record["value"], record["kind"])
            if error is not None:
                store.add_quarantine(conn, feed["feed_id"], record["value"],
                                     record["kind"], error)
                quarantined += 1
                continue
            fp = normalize.fingerprint(value, kind)
            store.upsert_indicator(conn, fp, value, kind, record["threat_type"],
                                   record["campaign"], record["first_seen"],
                                   record["confidence"])
            store.add_sighting(conn, fp, feed["feed_id"], record["first_seen"],
                               record["confidence"])
            for technique_id in record["ttps"]:
                store.add_ttp(conn, fp, technique_id, ttp.technique_name(technique_id))
            ingested += 1
    conn.commit()
    return {"ingested_records": ingested, "quarantined_records": quarantined}


def correlate(conn):
    """Apply corroboration boosts. Returns the number of indicators boosted."""
    boosted = 0
    for row in conn.execute(
        "SELECT fingerprint, confidence, feed_count FROM indicators WHERE feed_count > 1"
    ).fetchall():
        boosted_conf = min(
            row["confidence"] + (row["feed_count"] - 1) * CORROBORATION_BONUS_PER_FEED,
            CORROBORATION_CAP,
        )
        if boosted_conf > row["confidence"]:
            conn.execute(
                "UPDATE indicators SET confidence = ? WHERE fingerprint = ?",
                (boosted_conf, row["fingerprint"]),
            )
            boosted += 1
    conn.commit()
    return boosted


def build(path=":memory:"):
    """Ingest + correlate into a fresh store and return the connection."""
    conn = store.connect(path)
    summary = ingest(conn)
    summary["corroborated_indicators"] = correlate(conn)
    summary.update(store.counts(conn))
    return conn, summary
