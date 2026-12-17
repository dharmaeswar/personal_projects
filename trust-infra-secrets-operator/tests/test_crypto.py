import os

import pytest

from trust_infra import crypto


@pytest.fixture
def master_key():
    return os.urandom(32)


def test_round_trip(master_key):
    envelope = crypto.encrypt(b"db-password-123", master_key)
    assert crypto.decrypt(envelope, master_key) == b"db-password-123"


def test_empty_and_long_values(master_key):
    assert crypto.decrypt(crypto.encrypt(b"", master_key), master_key) == b""
    big = b"x" * 100_000
    assert crypto.decrypt(crypto.encrypt(big, master_key), master_key) == big


def test_each_encryption_uses_fresh_keys(master_key):
    a = crypto.encrypt(b"same", master_key)
    b = crypto.encrypt(b"same", master_key)
    assert a["ciphertext"] != b["ciphertext"]
    assert a["nonce"] != b["nonce"]


def test_tampered_ciphertext_rejected(master_key):
    envelope = crypto.encrypt(b"secret", master_key)
    envelope["ciphertext"] = envelope["ciphertext"][:-4] + "AAAA"
    with pytest.raises(ValueError, match="integrity"):
        crypto.decrypt(envelope, master_key)


def test_wrong_master_key_rejected(master_key):
    envelope = crypto.encrypt(b"secret", master_key)
    with pytest.raises(ValueError, match="integrity"):
        crypto.decrypt(envelope, os.urandom(32))


def test_short_master_key_rejected():
    with pytest.raises(ValueError):
        crypto.encrypt(b"secret", b"short")


def test_malformed_envelope_rejected(master_key):
    with pytest.raises(ValueError):
        crypto.decrypt({"nonce": "not-base64!!!"}, master_key)
