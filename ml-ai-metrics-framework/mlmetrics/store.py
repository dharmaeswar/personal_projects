"""Time-series store for metric samples (SQLite, plain SQL).

Each row is one observation: a metric name, a timestamp, a numeric
value, and the labels that identify the run (release, service, host).
The store is the project's SQL layer — the same shape a BigQuery or
DuckDB table would take, kept local so the whole pipeline runs with no
warehouse. Queries are parameterised; nothing is string-formatted.
"""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    metric TEXT NOT NULL,
    ts REAL NOT NULL,
    value REAL NOT NULL,
    release TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    host TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_samples_metric_ts ON samples (metric, ts);
CREATE INDEX IF NOT EXISTS idx_samples_release ON samples (release);
"""


class MetricStore:
    def __init__(self, path=":memory:"):
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def insert(self, metric, ts, value, release="", service="", host=""):
        self.conn.execute(
            "INSERT INTO samples (metric, ts, value, release, service, host)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (metric, float(ts), float(value), release, service, host),
        )

    def insert_many(self, rows):
        self.conn.executemany(
            "INSERT INTO samples (metric, ts, value, release, service, host)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(m, float(t), float(v), r, s, h) for (m, t, v, r, s, h) in rows],
        )
        self.conn.commit()

    def commit(self):
        self.conn.commit()

    def count(self, metric=None):
        if metric is None:
            return self.conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        return self.conn.execute(
            "SELECT COUNT(*) FROM samples WHERE metric = ?", (metric,)
        ).fetchone()[0]

    def series(self, metric, release=None, start=None, end=None):
        """Return [(ts, value), ...] ordered by time for one metric."""
        sql = "SELECT ts, value FROM samples WHERE metric = ?"
        params = [metric]
        if release is not None:
            sql += " AND release = ?"
            params.append(release)
        if start is not None:
            sql += " AND ts >= ?"
            params.append(float(start))
        if end is not None:
            sql += " AND ts <= ?"
            params.append(float(end))
        sql += " ORDER BY ts"
        return self.conn.execute(sql, params).fetchall()

    def releases(self):
        return [r[0] for r in self.conn.execute(
            "SELECT DISTINCT release FROM samples ORDER BY release").fetchall()]

    def metrics(self):
        return [r[0] for r in self.conn.execute(
            "SELECT DISTINCT metric FROM samples ORDER BY metric").fetchall()]

    def summary(self, metric, release=None):
        """SQL-side count/min/max/mean for one metric (and release)."""
        sql = ("SELECT COUNT(*), MIN(value), MAX(value), AVG(value)"
               " FROM samples WHERE metric = ?")
        params = [metric]
        if release is not None:
            sql += " AND release = ?"
            params.append(release)
        row = self.conn.execute(sql, params).fetchone()
        return {"count": row[0], "min": row[1], "max": row[2], "mean": row[3]}
