from trading_guardrails.approvals import ApprovalStore


def test_request_starts_pending():
    store = ApprovalStore()
    req = store.request("A1", "AAPL", "BUY", 100, 200.0, "big order", step=1)
    assert req.status == "PENDING"
    assert req.notional == 20_000.0
    assert req.request_id == "APR-00001"


def test_approve_then_double_approve_rejected():
    store = ApprovalStore()
    req = store.request("A1", "AAPL", "BUY", 100, 200.0, "big order", step=1)
    approved, error = store.approve(req.request_id, "desk", step=2)
    assert error is None and approved.status == "APPROVED"
    assert approved.decided_by == "desk"
    _, error2 = store.approve(req.request_id, "desk", step=3)
    assert error2 == "approval request is approved"


def test_reject_and_unknown_request():
    store = ApprovalStore()
    req = store.request("A1", "AAPL", "SELL", 10, 200.0, "anomaly", step=1)
    rejected, error = store.reject(req.request_id, "desk", step=2)
    assert error is None and rejected.status == "REJECTED"
    _, error2 = store.approve("APR-99999", "desk", step=2)
    assert error2 == "approval request not found"


def test_approval_expires_after_ttl_steps():
    store = ApprovalStore(ttl_steps=5)
    req = store.request("A1", "AAPL", "BUY", 100, 200.0, "big", step=1)
    got = store.get(req.request_id, step=7)
    assert got.status == "EXPIRED"
    _, error = store.approve(req.request_id, "desk", step=7)
    assert error == "approval request is expired"


def test_pending_for_lists_only_pending_for_account():
    store = ApprovalStore()
    r1 = store.request("A1", "AAPL", "BUY", 10, 200.0, "x", step=1)
    store.request("A2", "AAPL", "BUY", 10, 200.0, "x", step=1)
    store.approve(r1.request_id, "desk", step=2)
    assert store.pending_for("A1", step=3) == []
    assert len(store.pending_for("A2", step=3)) == 1
