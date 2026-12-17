import os

import pytest

from trust_infra import certs, crypto, operator
from trust_infra.store import Store

NOW = 1_700_000_000.0


@pytest.fixture
def ctx():
    store = Store()
    yield store, os.urandom(32)
    store.close()


def test_reconcile_creates_missing_secret(ctx):
    store, key = ctx
    claims = [{"name": "payments/db", "kind": "secret",
               "spec": {"value": "hunter2"}}]
    actions, metrics = operator.reconcile(store, key, claims, now=NOW)
    assert metrics["secrets_created"] == 1
    assert "created secret payments/db" in actions
    row = store.get_secret("payments/db")
    assert crypto.decrypt(row["envelope"], key) == b"hunter2"


def test_reconcile_is_idempotent(ctx):
    store, key = ctx
    claims = [{"name": "payments/db", "kind": "secret",
               "spec": {"value": "hunter2"}}]
    operator.reconcile(store, key, claims, now=NOW)
    _, metrics = operator.reconcile(store, key, claims, now=NOW)
    assert metrics["secrets_created"] == 0
    assert metrics["unchanged"] == 1


def test_reconcile_issues_certificate(ctx):
    store, key = ctx
    claims = [{"name": "web-tls", "kind": "certificate",
               "spec": {"subject": "web.internal", "validity_days": 90}}]
    _, metrics = operator.reconcile(store, key, claims, now=NOW)
    assert metrics["certs_issued"] == 1
    assert store.get_certificate("web-tls")["status"] == "active"


def test_reconcile_rotates_expiring_certificate(ctx):
    store, key = ctx
    claims = [{"name": "web-tls", "kind": "certificate",
               "spec": {"subject": "web.internal", "validity_days": 90,
                        "rotation_threshold_days": 7}}]
    operator.reconcile(store, key, claims, now=NOW)
    old_serial = store.get_certificate("web-tls")["serial"]
    _, metrics = operator.reconcile(
        store, key, claims, now=NOW + 85 * certs.DAY)
    assert metrics["certs_rotated"] == 1
    assert store.get_certificate("web-tls")["serial"] != old_serial


def test_reconcile_garbage_collects_removed_claims(ctx):
    store, key = ctx
    claims = [{"name": "payments/db", "kind": "secret",
               "spec": {"value": "x"}},
              {"name": "web-tls", "kind": "certificate",
               "spec": {"subject": "web.internal"}}]
    operator.reconcile(store, key, claims, now=NOW)
    _, metrics = operator.reconcile(store, key, [], now=NOW)
    assert metrics["secrets_deleted"] == 1
    assert metrics["certs_revoked"] == 1
    assert store.get_secret("payments/db") is None
    assert store.get_certificate("web-tls")["status"] == "revoked"


def test_reconcile_audits_every_action(ctx):
    store, key = ctx
    claims = [{"name": "payments/db", "kind": "secret",
               "spec": {"value": "x"}}]
    operator.reconcile(store, key, claims, now=NOW)
    entries = store.conn.execute("SELECT action FROM audit").fetchall()
    assert [e["action"] for e in entries] == ["secret.create"]
