import os

import pytest

from trust_infra import audit
from trust_infra.store import Store


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


def test_chain_verifies_clean(store):
    audit.append(store, "alice", "secret.create", "payments/db")
    audit.append(store, "bob", "certificate.rotate", "web-tls")
    ok, bad = audit.verify_chain(store)
    assert ok is True and bad is None


def test_empty_chain_verifies(store):
    ok, bad = audit.verify_chain(store)
    assert ok is True and bad is None


def test_tampered_entry_breaks_chain(store):
    audit.append(store, "alice", "secret.create", "payments/db")
    audit.append(store, "bob", "secret.read", "payments/db")
    store.conn.execute(
        "UPDATE audit SET action = 'secret.delete' WHERE seq = 1")
    store.conn.commit()
    ok, bad = audit.verify_chain(store)
    assert ok is False and bad == 1


def test_deleted_entry_breaks_chain(store):
    audit.append(store, "alice", "secret.create", "payments/db")
    audit.append(store, "bob", "secret.read", "payments/db")
    store.conn.execute("DELETE FROM audit WHERE seq = 1")
    store.conn.commit()
    ok, bad = audit.verify_chain(store)
    assert ok is False


def test_entries_listed_newest_first(store):
    audit.append(store, "alice", "secret.create", "a")
    audit.append(store, "alice", "secret.create", "b")
    entries = audit.list_entries(store)
    assert [e["resource"] for e in entries] == ["b", "a"]
