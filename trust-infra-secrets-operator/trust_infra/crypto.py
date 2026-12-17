# Envelope encryption for the secrets operator.
#
# DEMONSTRATION-GRADE CRYPTO ONLY. This module models the shape of envelope
# encryption (a per-secret data key, wrapped by a master key, with an HMAC
# integrity tag) using HMAC-SHA256 and a SHA-256 counter-mode keystream from
# the Python standard library. It is NOT production cryptography: there is
# no AES here, no KMS, and no hardware-backed key storage. A real Trust Infra
# team would use a KMS / HSM and an audited AEAD cipher. Nothing in this
# project should be used to protect real secrets.
import base64
import hashlib
import hmac
import os


def _keystream(key: bytes, nonce: bytes, nbytes: int) -> bytes:
    """SHA-256 counter-mode keystream (demonstration only, see header)."""
    out = bytearray()
    counter = 0
    while len(out) < nbytes:
        out.extend(hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:nbytes])


def _xor(data: bytes, keystream: bytes) -> bytes:
    return bytes(b ^ k for b, k in zip(data, keystream))


def encrypt(plaintext: bytes, master_key: bytes) -> dict:
    """Encrypt bytes under a fresh data key wrapped by the master key.

    Returns a JSON-safe envelope: base64 nonce, wrapped data key, ciphertext
    and an HMAC-SHA256 tag computed over nonce + ciphertext with the data key.
    """
    if not isinstance(plaintext, (bytes, bytearray)):
        raise TypeError("plaintext must be bytes")
    if len(master_key) < 16:
        raise ValueError("master key must be at least 16 bytes")
    data_key = os.urandom(32)
    nonce = os.urandom(16)
    ciphertext = _xor(bytes(plaintext), _keystream(data_key, nonce, len(plaintext)))
    wrapped_key = _xor(data_key, _keystream(master_key, nonce, len(data_key)))
    tag = hmac.new(data_key, nonce + ciphertext, hashlib.sha256).digest()
    return {
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "wrapped_key": base64.b64encode(wrapped_key).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def decrypt(envelope: dict, master_key: bytes) -> bytes:
    """Decrypt an envelope produced by encrypt(); raises on any tampering."""
    try:
        nonce = base64.b64decode(envelope["nonce"])
        wrapped_key = base64.b64decode(envelope["wrapped_key"])
        ciphertext = base64.b64decode(envelope["ciphertext"])
        tag = base64.b64decode(envelope["tag"])
    except (KeyError, ValueError) as exc:
        raise ValueError("malformed envelope") from exc
    if len(master_key) < 16:
        raise ValueError("master key must be at least 16 bytes")
    data_key = _xor(wrapped_key, _keystream(master_key, nonce, len(wrapped_key)))
    expected = hmac.new(data_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("integrity check failed: envelope was tampered with")
    return _xor(ciphertext, _keystream(data_key, nonce, len(ciphertext)))


def load_master_key() -> bytes:
    """Master key from TRUST_INFRA_MASTER_KEY (base64) or a fresh random one.

    A fresh key is generated per process when the variable is unset, which
    means secrets cannot be decrypted after a restart -- the same failure
    mode a real operator has when its KMS-backed key is unavailable.
    """
    raw = os.environ.get("TRUST_INFRA_MASTER_KEY")
    if raw:
        return base64.b64decode(raw)
    return os.urandom(32)
