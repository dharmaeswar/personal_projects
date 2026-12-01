"""IOC validation and normalization.

Accepts the indicator kinds a threat-intel pipeline sees most: IPv4,
domain, URL, MD5 and SHA-256 file hashes. Normalization is deliberately
strict: anything that does not parse goes to quarantine with a reason
instead of entering the store silently.
"""

import hashlib
import ipaddress
import re
from urllib.parse import urlparse

DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)"
    r"(\.[A-Za-z0-9-]{1,63}(?<!-))*\.[A-Za-z]{2,}$"
)
HEX_RE = re.compile(r"^[0-9a-fA-F]+$")

SUPPORTED_KINDS = ("ipv4", "domain", "url", "md5", "sha256")


def detect_kind(value):
    """Guess the IOC kind from the raw value, or None if it matches nothing."""
    value = value.strip()
    try:
        ipaddress.IPv4Address(value)
        return "ipv4"
    except ValueError:
        pass
    if HEX_RE.match(value) and len(value) == 64:
        return "sha256"
    if HEX_RE.match(value) and len(value) == 32:
        return "md5"
    if value.startswith(("http://", "https://")):
        return "url"
    if DOMAIN_RE.match(value):
        return "domain"
    return None


def normalize(value, kind):
    """Validate and normalize one indicator.

    Returns (normalized_value, kind, error). Exactly one of the first two
    and the error is set: on success error is None; on failure the value
    is None and error explains why.
    """
    raw = value.strip()
    if kind not in SUPPORTED_KINDS:
        return None, None, f"unsupported kind: {kind!r}"
    if kind == "ipv4":
        try:
            return str(ipaddress.IPv4Address(raw)), "ipv4", None
        except ValueError:
            return None, None, f"not a valid IPv4 address: {raw!r}"
    if kind == "domain":
        lowered = raw.lower().rstrip(".")
        if not DOMAIN_RE.match(lowered):
            return None, None, f"not a valid domain: {raw!r}"
        return lowered, "domain", None
    if kind == "url":
        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return None, None, f"not a valid http(s) URL: {raw!r}"
        host = parsed.netloc.lower()
        rebuilt = f"{parsed.scheme}://{host}{parsed.path or ''}"
        if parsed.query:
            rebuilt += f"?{parsed.query}"
        return rebuilt, "url", None
    if kind in ("md5", "sha256"):
        expected = 32 if kind == "md5" else 64
        if not HEX_RE.match(raw) or len(raw) != expected:
            return None, None, f"not a valid {kind} hash: {raw!r}"
        return raw.lower(), kind, None
    return None, None, f"unhandled kind: {kind!r}"


def fingerprint(value, kind):
    """Stable dedupe key for a normalized indicator."""
    return hashlib.sha256(f"{kind}:{value}".encode("utf-8")).hexdigest()
