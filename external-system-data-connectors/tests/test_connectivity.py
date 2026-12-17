"""Tests for connectors/connectivity.py (synthetic data only)."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from connectors.connectivity import (  # noqa: E402
    Certificate,
    Endpoint,
    classify_failure,
    diagnose,
    retry_delay_seconds,
)

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
GOOD_CERT = Certificate("db.customer.example", "Customer CA", NOW + timedelta(days=90))


def run(endpoint, **over):
    kw = dict(
        allowed_hosts=["*.customer.example"],
        trusted_issuers={"Customer CA"},
        granted_scopes={"read", "writeback"},
        required_scopes={"read"},
        now=NOW,
    )
    kw.update(over)
    return diagnose(endpoint, **kw)


def test_healthy_endpoint_passes_all_checks():
    d = run(Endpoint("https://db.customer.example:5432/data", GOOD_CERT))
    assert d.ok and len(d.checks) == 5


def test_plain_http_rejected():
    d = run(Endpoint("http://db.customer.example/data", GOOD_CERT))
    assert not d.ok and d.failures[0].name == "endpoint"


def test_host_not_allowlisted():
    d = run(Endpoint("https://evil.other.example/data",
                     Certificate("evil.other.example", "Customer CA",
                                 NOW + timedelta(days=1))))
    assert any(c.name == "network_access" and not c.ok for c in d.checks)


def test_expired_certificate():
    cert = Certificate("db.customer.example", "Customer CA", NOW - timedelta(days=1))
    d = run(Endpoint("https://db.customer.example/data", cert))
    assert any(c.name == "tls" and "expired" in c.detail for c in d.failures)


def test_hostname_mismatch_never_bypassed():
    cert = Certificate("other.customer.example", "Customer CA", NOW + timedelta(days=1))
    d = run(Endpoint("https://db.customer.example/data", cert))
    assert any("do not bypass" in c.detail for c in d.failures)


def test_untrusted_issuer():
    cert = Certificate("db.customer.example", "Unknown CA", NOW + timedelta(days=1))
    d = run(Endpoint("https://db.customer.example/data", cert))
    assert any(c.name == "tls" and not c.ok for c in d.checks)


def test_missing_scope_reported():
    d = run(Endpoint("https://db.customer.example/data", GOOD_CERT),
            required_scopes={"read", "admin"})
    assert any(c.name == "auth" and "admin" in c.detail for c in d.failures)


def test_all_failures_reported_not_just_first():
    d = run(Endpoint("http://nope.other.example/data", None),
            required_scopes={"admin"})
    assert len(d.failures) >= 3


def test_proxy_validation():
    ok = run(Endpoint("https://db.customer.example/data", GOOD_CERT,
                      proxy_url="http://proxy.customer.example:8080"))
    assert ok.ok
    bad = run(Endpoint("https://db.customer.example/data", GOOD_CERT,
                       proxy_url="not-a-url"))
    assert any(c.name == "proxy" and not c.ok for c in bad.checks)


def test_classify_failure_categories():
    assert classify_failure("SSL certificate verify failed")[0] == "tls"
    assert classify_failure("HTTP 403 Forbidden")[0] == "auth"
    assert classify_failure("connection timed out")[0] == "network"
    assert classify_failure("something odd")[0] == "unknown"


def test_retry_backoff_capped():
    assert retry_delay_seconds(1) == 1.0
    assert retry_delay_seconds(3) == 4.0
    assert retry_delay_seconds(20) == 60.0
