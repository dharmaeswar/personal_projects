import pytest

from trust_infra.store import Store


@pytest.fixture
def store():
    s = Store()
    yield s
    s.close()


def test_secret_create_and_version_bump(store):
    v1 = store.put_secret("payments/db", {"ciphertext": "abc"})
    assert v1 == 1
    v2 = store.put_secret("payments/db", {"ciphertext": "def"})
    assert v2 == 2
    row = store.get_secret("payments/db")
    assert row["envelope"] == {"ciphertext": "def"}
    assert row["version"] == 2


def test_secret_missing_returns_none(store):
    assert store.get_secret("nope") is None


def test_secret_delete_and_list(store):
    store.put_secret("a/x", {"ciphertext": "1"})
    store.put_secret("b/y", {"ciphertext": "2"})
    assert store.list_secrets() == ["a/x", "b/y"]
    assert store.delete_secret("a/x") == 1
    assert store.delete_secret("a/x") == 0
    assert store.list_secrets() == ["b/y"]


def test_certificate_round_trip(store):
    cert = {"name": "web-tls", "subject": "web.internal", "serial": "abc",
            "fingerprint": "ff" * 32, "not_before": 1000.0,
            "not_after": 2000.0, "status": "active"}
    assert store.put_certificate(cert) == 1
    assert store.put_certificate(cert) == 2
    got = store.get_certificate("web-tls")
    assert got["subject"] == "web.internal"
    assert got["version"] == 2
    assert store.get_certificate("missing") is None


def test_claims_round_trip(store):
    store.put_claim("payments/db", "secret", {"value": "x"})
    store.put_claim("web-tls", "certificate", {"subject": "web.internal"})
    claims = store.list_claims()
    assert [c["name"] for c in claims] == ["payments/db", "web-tls"]
    assert claims[0]["spec"] == {"value": "x"}
    assert store.delete_claim("payments/db") == 1
    assert [c["name"] for c in store.list_claims()] == ["web-tls"]
