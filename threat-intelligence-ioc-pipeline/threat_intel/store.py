"""SQLite store for normalized threat intelligence.

Schema mirrors what the production version would keep in PostgreSQL:
indicators (one row per unique IOC), sightings (one row per feed that
reported it), indicator_ttps (TTP labels per indicator) and campaigns
(grouped indicators). SQLite is used here so the project runs with no
server; the SQL is plain and portable.
"""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS feeds (
    feed_id TEXT PRIMARY KEY,
    feed_name TEXT NOT NULL,
    reliability REAL NOT NULL CHECK (reliability BETWEEN 0 AND 1)
);
CREATE TABLE IF NOT EXISTS indicators (
    fingerprint TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    kind TEXT NOT NULL,
    threat_type TEXT,
    campaign TEXT,
    first_seen TEXT,
    confidence INTEGER NOT NULL CHECK (confidence BETWEEN 0 AND 100),
    feed_count INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sightings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL REFERENCES indicators(fingerprint),
    feed_id TEXT NOT NULL REFERENCES feeds(feed_id),
    first_seen TEXT,
    confidence INTEGER NOT NULL,
    UNIQUE (fingerprint, feed_id)
);
CREATE TABLE IF NOT EXISTS indicator_ttps (
    fingerprint TEXT NOT NULL REFERENCES indicators(fingerprint),
    technique_id TEXT NOT NULL,
    technique_name TEXT,
    PRIMARY KEY (fingerprint, technique_id)
);
CREATE TABLE IF NOT EXISTS quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feed_id TEXT NOT NULL,
    raw_value TEXT NOT NULL,
    declared_kind TEXT,
    reason TEXT NOT NULL
);
"""


def connect(path=":memory:"):
    # check_same_thread=False: the API server answers each connection on
    # its own thread, so the shared connection must allow cross-thread use.
    # Callers that serve concurrently must serialize access (see api.py).
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_feed(conn, feed):
    conn.execute(
        "INSERT OR REPLACE INTO feeds (feed_id, feed_name, reliability) VALUES (?, ?, ?)",
        (feed["feed_id"], feed["feed_name"], feed["reliability"]),
    )


def upsert_indicator(conn, fingerprint, value, kind, threat_type, campaign,
                     first_seen, confidence):
    """Insert or merge an indicator; merging keeps the earliest first_seen
    and the highest confidence, and counts distinct feeds."""
    row = conn.execute(
        "SELECT first_seen, confidence, feed_count, campaign FROM indicators WHERE fingerprint = ?",
        (fingerprint,),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO indicators (fingerprint, value, kind, threat_type, campaign,"
            " first_seen, confidence, feed_count) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
            (fingerprint, value, kind, threat_type, campaign, first_seen, confidence),
        )
    else:
        merged_first = min(row["first_seen"], first_seen) if row["first_seen"] else first_seen
        merged_conf = max(row["confidence"], confidence)
        merged_campaign = campaign or row["campaign"]
        conn.execute(
            "UPDATE indicators SET first_seen = ?, confidence = ?, campaign = ?,"
            " feed_count = feed_count + 1 WHERE fingerprint = ?",
            (merged_first, merged_conf, merged_campaign, fingerprint),
        )


def add_sighting(conn, fingerprint, feed_id, first_seen, confidence):
    conn.execute(
        "INSERT OR IGNORE INTO sightings (fingerprint, feed_id, first_seen, confidence)"
        " VALUES (?, ?, ?, ?)",
        (fingerprint, feed_id, first_seen, confidence),
    )


def add_ttp(conn, fingerprint, technique_id, technique_name):
    conn.execute(
        "INSERT OR IGNORE INTO indicator_ttps (fingerprint, technique_id, technique_name)"
        " VALUES (?, ?, ?)",
        (fingerprint, technique_id, technique_name),
    )


def add_quarantine(conn, feed_id, raw_value, declared_kind, reason):
    conn.execute(
        "INSERT INTO quarantine (feed_id, raw_value, declared_kind, reason)"
        " VALUES (?, ?, ?, ?)",
        (feed_id, raw_value, declared_kind, reason),
    )


def get_indicator(conn, fingerprint):
    row = conn.execute(
        "SELECT * FROM indicators WHERE fingerprint = ?", (fingerprint,)
    ).fetchone()
    if row is None:
        return None
    data = dict(row)
    data["ttps"] = [dict(r) for r in conn.execute(
        "SELECT technique_id, technique_name FROM indicator_ttps"
        " WHERE fingerprint = ? ORDER BY technique_id", (fingerprint,))]
    data["sightings"] = [dict(r) for r in conn.execute(
        "SELECT feed_id, first_seen, confidence FROM sightings"
        " WHERE fingerprint = ? ORDER BY feed_id", (fingerprint,))]
    return data


def list_indicators(conn, kind=None, min_confidence=None, campaign=None):
    query = "SELECT * FROM indicators WHERE 1=1"
    params = []
    if kind:
        query += " AND kind = ?"
        params.append(kind)
    if min_confidence is not None:
        query += " AND confidence >= ?"
        params.append(min_confidence)
    if campaign:
        query += " AND campaign = ?"
        params.append(campaign)
    query += " ORDER BY confidence DESC, value"
    return [dict(r) for r in conn.execute(query, params)]


def list_campaigns(conn):
    rows = conn.execute(
        "SELECT campaign, COUNT(*) AS indicator_count,"
        " MAX(confidence) AS max_confidence, MIN(first_seen) AS first_seen"
        " FROM indicators WHERE campaign IS NOT NULL"
        " GROUP BY campaign ORDER BY max_confidence DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def list_ttps(conn):
    """TTP rollup: one row per MITRE technique, with how many indicators
    carry it, the highest indicator confidence, and the campaigns it
    appears in. This is what analysts query when they ask 'which
    techniques are we seeing, and where?'."""
    rows = conn.execute(
        "SELECT t.technique_id, t.technique_name,"
        " COUNT(DISTINCT t.fingerprint) AS indicator_count,"
        " MAX(i.confidence) AS max_confidence,"
        " GROUP_CONCAT(DISTINCT i.campaign) AS campaigns"
        " FROM indicator_ttps t JOIN indicators i"
        "   ON i.fingerprint = t.fingerprint"
        " GROUP BY t.technique_id, t.technique_name"
        " ORDER BY indicator_count DESC, max_confidence DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def counts(conn):
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM indicators) AS indicators,"
        " (SELECT COUNT(*) FROM sightings) AS sightings,"
        " (SELECT COUNT(*) FROM quarantine) AS quarantined,"
        " (SELECT COUNT(*) FROM indicator_ttps) AS ttp_links"
    ).fetchone()
    return dict(row)
