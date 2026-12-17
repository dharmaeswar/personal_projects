import pytest

from trust_infra import certs
from trust_infra.store import Store

NOW = 1_700_000_000.0


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


def test_issue_sets_fingerprint_and_window(store):
    cert = certs.issue_certificate(store, "web-tls", "web.internal",
                                   validity_days=90, now=NOW)
    assert cert["not_before"] == NOW
    assert cert["not_after"] == NOW + 90 * certs.DAY
    assert len(cert["fingerprint"]) == 64
    assert cert["status"] == "active"
    assert store.get_certificate("web-tls")["serial"] == cert["serial"]


def test_rotation_due_inside_window(store):
    cert = certs.issue_certificate(store, "web-tls", "web.internal",
                                   validity_days=10, now=NOW)
    assert certs.rotation_due(cert, threshold_days=7, now=NOW + 4 * certs.DAY)
    assert not certs.rotation_due(cert, threshold_days=7, now=NOW)


def test_rotation_due_for_expired(store):
    cert = certs.issue_certificate(store, "web-tls", "web.internal",
                                   validity_days=10, now=NOW)
    assert certs.rotation_due(cert, now=NOW + 11 * certs.DAY)


def test_revoke_and_revoke_missing(store):
    certs.issue_certificate(store, "web-tls", "web.internal", now=NOW)
    assert certs.revoke_certificate(store, "web-tls") is True
    revoked = store.get_certificate("web-tls")
    assert revoked["status"] == "revoked"
    assert certs.rotation_due(revoked, now=NOW) is False
    assert certs.revoke_certificate(store, "missing") is False


def test_expiring_soon_sorted(store):
    certs.issue_certificate(store, "late", "late.internal",
                            validity_days=30, now=NOW)
    certs.issue_certificate(store, "soon", "soon.internal",
                            validity_days=5, now=NOW)
    certs.issue_certificate(store, "far", "far.internal",
                            validity_days=300, now=NOW)
    due = certs.expiring_soon(store, threshold_days=7, now=NOW)
    assert [c["name"] for c in due] == ["soon"]
