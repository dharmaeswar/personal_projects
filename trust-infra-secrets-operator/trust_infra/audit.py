# Append-only, hash-chained audit log.
#
# Every operator action appends one row whose hash covers the previous
# row's hash, so deleting or editing an earlier entry breaks the chain
# and verify_chain() reports it. This models the audit trail a Trust
# Infra team needs to prove who issued, rotated or revoked a secret.
import hashlib
import json
import time

GENESIS = "0" * 64


def _canonical(entry):
    return json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()


def append(store, actor, action, resource, now=None):
    """Append one audit entry; returns the entry hash."""
    now = time.time() if now is None else now
    row = store.conn.execute(
        "SELECT entry_hash FROM audit ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    prev = row["entry_hash"] if row is not None else GENESIS
    body = {"ts": now, "actor": actor, "action": action, "resource": resource}
    entry_hash = hashlib.sha256(prev.encode() + _canonical(body)).hexdigest()
    store.conn.execute(
        "INSERT INTO audit (ts, actor, action, resource, prev_hash,"
        " entry_hash) VALUES (?, ?, ?, ?, ?, ?)",
        (now, actor, action, resource, prev, entry_hash),
    )
    store.conn.commit()
    return entry_hash


def verify_chain(store):
    """Replay the chain; returns (ok, bad_seq_or_None)."""
    rows = store.conn.execute(
        "SELECT * FROM audit ORDER BY seq").fetchall()
    prev = GENESIS
    for row in rows:
        body = {"ts": row["ts"], "actor": row["actor"],
                "action": row["action"], "resource": row["resource"]}
        expected = hashlib.sha256(
            prev.encode() + _canonical(body)).hexdigest()
        if row["prev_hash"] != prev or row["entry_hash"] != expected:
            return False, row["seq"]
        prev = row["entry_hash"]
    return True, None


def list_entries(store, limit=100):
    rows = store.conn.execute(
        "SELECT * FROM audit ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
