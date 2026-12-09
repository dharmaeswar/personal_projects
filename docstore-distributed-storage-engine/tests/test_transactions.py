"""Tests for docstore.transactions: optimistic multi-key commits."""

import pytest

from docstore.cluster import Cluster
from docstore.transactions import (
    Transaction,
    TransactionAbortedError,
    TransactionConflictError,
    run_transaction,
)


def _cluster():
    cluster = Cluster(["n1", "n2", "n3"])
    cluster.put("a", 1)
    cluster.put("b", 2)
    return cluster


def test_commit_applies_buffered_writes_atomically():
    cluster = _cluster()
    txn = Transaction(cluster)
    assert txn.read("a") == 1
    txn.put("a", 10)
    txn.put("c", 3)
    written = txn.commit()
    assert written == ["a", "c"]
    assert cluster.get("a") == 10
    assert cluster.get("c") == 3
    assert txn.committed is True


def test_commit_conflict_aborts_and_writes_nothing():
    cluster = _cluster()
    txn = Transaction(cluster)
    assert txn.read("a") == 1
    cluster.put("a", 99)  # concurrent writer moves the version
    txn.put("a", 10)
    txn.put("b", 20)
    with pytest.raises(TransactionConflictError):
        txn.commit()
    assert cluster.get("a") == 99
    assert cluster.get("b") == 2  # buffered write never landed


def test_conflict_on_unread_write_key_is_not_checked():
    # A blind write to a key the transaction never read overwrites it
    # (last writer wins); only read keys are validated.
    cluster = _cluster()
    txn = Transaction(cluster)
    txn.put("a", 10)
    cluster.put("a", 99)
    assert txn.commit() == ["a"]
    assert cluster.get("a") == 10


def test_read_your_own_writes():
    cluster = _cluster()
    txn = Transaction(cluster)
    txn.put("a", 10)
    assert txn.read("a") == 10
    assert cluster.get("a") == 1  # not visible outside until commit
    txn.commit()
    assert cluster.get("a") == 10


def test_abort_discards_writes():
    cluster = _cluster()
    txn = Transaction(cluster)
    txn.put("a", 10)
    txn.abort()
    assert cluster.get("a") == 1
    with pytest.raises(TransactionAbortedError):
        txn.put("b", 5)
    with pytest.raises(TransactionAbortedError):
        txn.commit()


def test_delete_buffers_a_tombstone():
    cluster = _cluster()
    txn = Transaction(cluster)
    assert txn.read("a") == 1
    txn.delete("a")
    assert txn.commit() == ["a"]
    assert cluster.get("a") is None


def test_read_missing_key_records_version_zero():
    cluster = _cluster()
    txn = Transaction(cluster)
    assert txn.read("ghost") is None
    txn.put("ghost", 7)
    assert txn.commit() == ["ghost"]
    assert cluster.get("ghost") == 7


def test_run_transaction_helper_commits():
    cluster = _cluster()

    def move(txn):
        txn.put("a", txn.read("a") + 100)
        txn.put("b", txn.read("b") + 100)

    assert run_transaction(cluster, move) == ["a", "b"]
    assert cluster.get("a") == 101
    assert cluster.get("b") == 102


def test_run_transaction_helper_aborts_on_error():
    cluster = _cluster()

    def failing(txn):
        txn.put("a", 10)
        raise ValueError("boom")

    with pytest.raises(ValueError):
        run_transaction(cluster, failing)
    assert cluster.get("a") == 1


def test_second_transaction_after_conflict_succeeds():
    cluster = _cluster()
    first = Transaction(cluster)
    first.read("a")
    cluster.put("a", 99)
    with pytest.raises(TransactionConflictError):
        first.commit()
    second = Transaction(cluster)
    assert second.read("a") == 99
    second.put("a", 100)
    assert second.commit() == ["a"]
    assert cluster.get("a") == 100
