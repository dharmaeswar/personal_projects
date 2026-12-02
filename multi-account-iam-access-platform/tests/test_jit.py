import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.jit import JITStore

NOW = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)
ROLE = "arn:aws:iam::100000000002:role/ProdReadOnly"


def _store_with_approved(duration=60):
    store = JITStore()
    req = store.request_access("eng-ana", ROLE, "100000000002",
                               ["s3:GetObject"], duration, "investigate errors", now=NOW)
    store.approve(req.request_id, "mgr-cara", now=NOW)
    return store, req


def test_request_then_approve_sets_expiry():
    store, req = _store_with_approved(60)
    assert req.status == "approved"
    assert req.approver == "mgr-cara"
    assert req.expires_at == NOW + timedelta(minutes=60)
    assert req.is_active(NOW + timedelta(minutes=30)) is True
    assert req.is_active(NOW + timedelta(minutes=60)) is False


def test_self_approval_rejected():
    store = JITStore()
    req = store.request_access("eng-ana", ROLE, "100000000002",
                               ["s3:GetObject"], 60, "need access", now=NOW)
    with pytest.raises(ValueError, match="separation of duties"):
        store.approve(req.request_id, "eng-ana", now=NOW)


def test_approve_twice_rejected():
    store, req = _store_with_approved()
    with pytest.raises(ValueError, match="cannot approve"):
        store.approve(req.request_id, "mgr-cara", now=NOW)


def test_deny_flow():
    store = JITStore()
    req = store.request_access("eng-ana", ROLE, "100000000002",
                               ["s3:GetObject"], 60, "need access", now=NOW)
    denied = store.deny(req.request_id, "mgr-cara")
    assert denied.status == "denied"
    assert denied.is_active(NOW) is False


def test_revoke_approved_grant():
    store, req = _store_with_approved()
    revoked = store.revoke(req.request_id)
    assert revoked.status == "revoked"
    assert revoked.is_active(NOW) is False


def test_sweep_expired_marks_expired():
    store, req = _store_with_approved(60)
    swept = store.sweep_expired(NOW + timedelta(minutes=61))
    assert swept == [req.request_id]
    assert req.status == "expired"
    assert store.active_grants(NOW + timedelta(minutes=61)) == []


def test_sweep_leaves_active_grants_alone():
    store, req = _store_with_approved(60)
    assert store.sweep_expired(NOW + timedelta(minutes=30)) == []
    assert store.active_grants(NOW + timedelta(minutes=30)) == [req]


def test_request_validation():
    store = JITStore()
    with pytest.raises(ValueError, match="duration"):
        store.request_access("a", ROLE, "1", ["s3:GetObject"], 0, "r", now=NOW)
    with pytest.raises(ValueError, match="duration"):
        store.request_access("a", ROLE, "1", ["s3:GetObject"], 481, "r", now=NOW)
    with pytest.raises(ValueError, match="at least one action"):
        store.request_access("a", ROLE, "1", [], 60, "r", now=NOW)
    with pytest.raises(ValueError, match="reason"):
        store.request_access("a", ROLE, "1", ["s3:GetObject"], 60, "  ", now=NOW)


def test_unknown_request_id():
    store = JITStore()
    with pytest.raises(ValueError, match="unknown JIT request"):
        store.approve("jit-9999", "mgr-cara", now=NOW)


def test_jit_never_creates_standing_access():
    store, _ = _store_with_approved()
    assert store.standing_access_count() == 0
