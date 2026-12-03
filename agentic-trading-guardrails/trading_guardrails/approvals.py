"""Explicit trade approvals: orders over a notional threshold, or flagged
by anomaly detection, cannot execute until a human (or an approver agent
with the trade:approve scope) explicitly approves them.

Approvals are step-counted, not wall-clocked, so every run is
deterministic: an approval expires after ``ttl_steps`` service steps.
"""

from dataclasses import dataclass, field


@dataclass
class ApprovalRequest:
    request_id: str
    account_id: str
    symbol: str
    side: str
    qty: int
    limit_price: float
    reason: str
    status: str = "PENDING"
    created_step: int = 0
    decided_by: str = ""
    notional: float = field(init=False)

    def __post_init__(self):
        self.notional = round(self.qty * self.limit_price, 2)


class ApprovalStore:
    def __init__(self, ttl_steps=50):
        self.ttl_steps = ttl_steps
        self.requests = {}
        self._next_id = 1

    def request(self, account_id, symbol, side, qty, limit_price, reason,
                step):
        req = ApprovalRequest(
            request_id=f"APR-{self._next_id:05d}",
            account_id=account_id,
            symbol=symbol,
            side=side,
            qty=qty,
            limit_price=limit_price,
            reason=reason,
            created_step=step,
        )
        self._next_id += 1
        self.requests[req.request_id] = req
        return req

    def _expire(self, req, step):
        if req.status == "PENDING" and step - req.created_step > self.ttl_steps:
            req.status = "EXPIRED"
        return req

    def get(self, request_id, step):
        req = self.requests.get(request_id)
        if req is None:
            return None
        return self._expire(req, step)

    def approve(self, request_id, approver, step):
        req = self.get(request_id, step)
        if req is None:
            return None, "approval request not found"
        if req.status != "PENDING":
            return None, f"approval request is {req.status.lower()}"
        req.status = "APPROVED"
        req.decided_by = approver
        return req, None

    def reject(self, request_id, approver, step):
        req = self.get(request_id, step)
        if req is None:
            return None, "approval request not found"
        if req.status != "PENDING":
            return None, f"approval request is {req.status.lower()}"
        req.status = "REJECTED"
        req.decided_by = approver
        return req, None

    def pending_for(self, account_id, step):
        out = []
        for req in self.requests.values():
            self._expire(req, step)
            if req.account_id == account_id and req.status == "PENDING":
                out.append(req)
        return out
