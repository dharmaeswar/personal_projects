"""Tests for IOC validation and normalization."""

import pytest

from threat_intel import normalize


@pytest.mark.parametrize("value,kind,expected", [
    ("185.220.101.47", "ipv4", "185.220.101.47"),
    ("  203.0.113.88 ", "ipv4", "203.0.113.88"),
    ("Malicious-Update.EXAMPLE.net", "domain", "malicious-update.example.net"),
    ("malicious-update.example.net.", "domain", "malicious-update.example.net"),
    ("HTTP://Example.COM/PATH?a=1", "url", "http://example.com/PATH?a=1"),
    ("9F86D081884C7D659A2FEAA0C55AD015A3BF4F1B2B0B822CD15D6C15B0F00A08",
     "sha256", "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"),
    ("D41D8CD98F00B204E9800998ECF8427E", "md5", "d41d8cd98f00b204e9800998ecf8427e"),
])
def test_normalize_valid(value, kind, expected):
    got, got_kind, error = normalize.normalize(value, kind)
    assert error is None
    assert got == expected
    assert got_kind == kind


@pytest.mark.parametrize("value,kind", [
    ("BAD VALUE !!", "ipv4"),
    ("999.1.1.1", "ipv4"),
    ("not a domain!!", "domain"),
    ("-bad.example.com", "domain"),
    ("ftp://example.com/file", "url"),
    ("example.com/no-scheme", "url"),
    ("abc123", "md5"),
    ("zz" * 32, "sha256"),
    ("185.220.101.47", "domain"),
])
def test_normalize_invalid(value, kind):
    got, got_kind, error = normalize.normalize(value, kind)
    assert got is None
    assert error is not None


def test_unsupported_kind():
    _, _, error = normalize.normalize("x", "email")
    assert "unsupported kind" in error


@pytest.mark.parametrize("value,expected", [
    ("185.220.101.47", "ipv4"),
    ("example.net", "domain"),
    ("http://example.net/a", "url"),
    ("a" * 64, "sha256"),
    ("b" * 32, "md5"),
    ("not an indicator !!", None),
])
def test_detect_kind(value, expected):
    assert normalize.detect_kind(value) == expected


def test_fingerprint_is_stable_and_kind_scoped():
    a = normalize.fingerprint("185.220.101.47", "ipv4")
    assert a == normalize.fingerprint("185.220.101.47", "ipv4")
    assert a != normalize.fingerprint("185.220.101.47", "domain")
