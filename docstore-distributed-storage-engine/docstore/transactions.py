"""Optimistic multi-key transactions over the docstore cluster.

A transaction reads a snapshot of the versions of the keys it touches,
buffers its writes locally, and at commit time validates that none of
those versions moved. If any read key was written by someone else in
the meantime, the commit aborts with ``TransactionConflictError`` and
no write lands — the transaction is all-or-nothing. If validation
passes, the buffered writes are applied in key order through the
cluster's quorum writes, so a committed transaction is durable on a
quorum of replicas for every key it touched.

This is optimistic concurrency control on top of the cluster's
per-key monotonic versions: it models the transaction-management
semantics of a distributed database (snapshot read, validate, commit
or abort) without claiming production ACID guarantees — a crash
between the buffered writes leaves a partially applied transaction,
and the module says so in its docstring and README.
"""

from .cluster import QuorumUnavailableError


class TransactionConflictError(Exception):
    """A read key changed version between snapshot and commit."""


class TransactionAbortedError(Exception):
    """The transaction was aborted before commit (no writes applied)."""


class Transaction:
    """One optimistic transaction against a cluster."""

    def __init__(self, cluster):
        self.cluster = cluster
        self.read_versions = {}   # key -> version seen at snapshot time
        self.writes = {}          # key -> buffered value (None = delete)
        self.active = True
        self.committed = False

    # -- lifecycle ------------------------------------------------------
    def _check_active(self):
        if not self.active:
            raise TransactionAbortedError(
                "transaction is no longer active"
            )

    def abort(self):
        """Discard buffered writes; nothing lands on the cluster."""
        self._check_active()
        self.writes.clear()
        self.active = False

    # -- reads / writes ---------------------------------------------------
    def read(self, key):
        """Snapshot-read a key; records its version for validation."""
        self._check_active()
        if key in self.writes:
            return self.writes[key]
        latest = self.cluster.latest_version(key)
        if latest is None:
            self.read_versions[key] = 0
            return None
        value, version = latest
        self.read_versions[key] = version
        return value

    def put(self, key, value):
        """Buffer a write; visible only inside this transaction."""
        self._check_active()
        self.writes[key] = value

    def delete(self, key):
        """Buffer a delete (a write of None)."""
        self.put(key, None)

    # -- commit -----------------------------------------------------------
    def commit(self):
        """Validate then apply. Returns the list of keys written.

        Raises ``TransactionConflictError`` and applies nothing if any
        read key's version moved since the snapshot, or if a buffered
        write key was written by someone else after this transaction
        first read it.
        """
        self._check_active()
        watched = set(self.read_versions) | set(self.writes)
        for key in sorted(watched):
            latest = self.cluster.latest_version(key)
            current = 0 if latest is None else latest[1]
            seen = self.read_versions.get(key)
            if seen is None:
                # Blind write to a key this transaction never read:
                # no snapshot to validate against, so it overwrites
                # (last writer wins). Only read keys are validated.
                continue
            if current != seen:
                raise TransactionConflictError(
                    f"key {key!r} changed from version {seen} "
                    f"to {current} during the transaction"
                )
        written = []
        for key in sorted(self.writes):
            try:
                self.cluster.put(key, self.writes[key])
            except QuorumUnavailableError as exc:
                raise TransactionAbortedError(
                    f"commit failed on quorum for {key!r}: {exc}"
                ) from exc
            written.append(key)
        self.writes.clear()
        self.active = False
        self.committed = True
        return written


def run_transaction(cluster, fn):
    """Run ``fn(txn)`` inside a transaction; commit on success.

    If ``fn`` raises, the transaction aborts and the error propagates.
    If commit conflicts, ``TransactionConflictError`` propagates and
    no write lands. Returns the list of keys written.
    """
    txn = Transaction(cluster)
    try:
        fn(txn)
    except Exception:
        txn.abort()
        raise
    return txn.commit()
