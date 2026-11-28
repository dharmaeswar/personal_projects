"""Payments service: peer-to-peer sends, money requests, and refunds.

Orchestrates identity (limits), ledger (money movement), compliance
(screening + audit), the event bus (payment lifecycle events), and the
cache (idempotency keys + balance reads). Every send is idempotent: a
retry with the same idempotency key returns the original receipt instead
of moving money twice.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from .cache import RedisCache
from .compliance import BLOCKED_PAYEES, Compliance
from .events import EventBus
from .identity import IdentityStore
from .ledger import Ledger, money
from .observability import Observability

IDEMPOTENCY_TTL_SECONDS = 24 * 3600
BALANCE_CACHE_TTL_SECONDS = 30


@dataclass
class Payment:
    payment_id: str
    sender: str
    recipient: str
    amount: Decimal
    note: str
    status: str  # completed | refunded | failed
    idempotency_key: str
    review: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class MoneyRequest:
    request_id: str
    requester: str
    payer: str
    amount: Decimal
    note: str
    status: str = "pending"  # pending | paid | declined


class PaymentService:
    def __init__(self, identities: IdentityStore | None = None,
                 ledger: Ledger | None = None,
                 bus: EventBus | None = None,
                 cache: RedisCache | None = None,
                 compliance: Compliance | None = None,
                 observability: Observability | None = None) -> None:
        self.identities = identities or IdentityStore()
        self.ledger = ledger or Ledger()
        self.bus = bus or EventBus()
        self.cache = cache or RedisCache()
        self.compliance = compliance or Compliance()
        self.obs = observability or Observability()
        self.payments: dict[str, Payment] = {}
        self.requests: dict[str, MoneyRequest] = {}
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq:06d}"

    def balance(self, user_id: str) -> Decimal:
        """Balance read through the Redis-shaped cache (30s TTL)."""
        key = f"balance:{user_id}"
        cached = self.cache.get(key)
        if cached is not None:
            return Decimal(cached)
        value = self.ledger.balance(user_id)
        self.cache.set(key, str(value), ttl_seconds=BALANCE_CACHE_TTL_SECONDS)
        return value

    def _invalidate_balance(self, *user_ids: str) -> None:
        for uid in user_ids:
            self.cache.delete(f"balance:{uid}")

    def send(self, sender: str, recipient: str, amount, note: str = "",
             idempotency_key: str | None = None) -> Payment:
        started = time.time()
        amount = money(amount)
        key = idempotency_key or self._next_id("idem")
        cached = self.cache.get(f"idem:{key}")
        if cached is not None:
            self.obs.count("payments.idempotent_replay")
            return self.payments[cached]
        try:
            sender_user = self.identities.get(sender)
            try:
                self.identities.get(recipient)
            except KeyError:
                # A blocked test payee is not a registered user; let the
                # compliance screen refuse it with a plain reason instead
                # of a bare KeyError.
                if recipient not in BLOCKED_PAYEES:
                    raise
            if amount <= 0:
                raise ValueError("amount must be positive")
            now = datetime.now(timezone.utc)
            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
            month_start = (now.replace(day=1, hour=0, minute=0, second=0,
                                      microsecond=0)).isoformat()
            sent_today = self.ledger.sent_total(sender, since=day_start)
            if sent_today + amount > sender_user.daily_limit():
                raise ValueError(
                    f"amount {amount} would exceed daily limit "
                    f"{sender_user.daily_limit()} for level {sender_user.level} "
                    f"(already sent {sent_today} today)")
            sent_this_month = self.ledger.sent_total(sender, since=month_start)
            if sent_this_month + amount > sender_user.monthly_limit():
                raise ValueError(
                    f"amount {amount} would exceed monthly limit "
                    f"{sender_user.monthly_limit()} for level {sender_user.level}")
            screen = self.compliance.screen(sender, recipient, amount)
            if not screen.allowed:
                raise ValueError(f"payment blocked by compliance: {screen.reasons}")
            self.bus.publish("payment.created", sender,
                             {"sender": sender, "recipient": recipient,
                              "amount": str(amount), "note": note})
            debit, _credit = self.ledger.transfer(
                sender, recipient, amount, reference=self._next_id("pay"))
            payment = Payment(payment_id=debit.reference, sender=sender,
                              recipient=recipient, amount=amount, note=note,
                              status="completed", idempotency_key=key,
                              review=screen.review)
            self.payments[payment.payment_id] = payment
            self.cache.set(f"idem:{key}", payment.payment_id,
                           ttl_seconds=IDEMPOTENCY_TTL_SECONDS)
            self._invalidate_balance(sender, recipient)
            self.bus.publish("payment.completed", sender,
                             {"payment_id": payment.payment_id,
                              "amount": str(amount), "review": screen.review})
            self.compliance.record("payment.completed", {
                "payment_id": payment.payment_id, "sender": sender,
                "recipient": recipient, "amount": str(amount)})
            self.obs.count("payments.completed")
            if screen.review:
                self.obs.count("payments.flagged_for_review")
            return payment
        except Exception as exc:
            self.bus.publish("payment.failed", sender,
                             {"sender": sender, "recipient": recipient,
                              "amount": str(amount), "error": str(exc)})
            self.obs.count("payments.failed")
            self.obs.log("error", "payment.failed", sender=sender,
                         recipient=recipient, error=str(exc))
            raise
        finally:
            self.obs.observe("payments.send_ms", (time.time() - started) * 1000)

    def request_money(self, requester: str, payer: str, amount, note: str = "") -> MoneyRequest:
        amount = money(amount)
        if amount <= 0:
            raise ValueError("amount must be positive")
        self.identities.get(requester)
        self.identities.get(payer)
        req = MoneyRequest(request_id=self._next_id("req"), requester=requester,
                           payer=payer, amount=amount, note=note)
        self.requests[req.request_id] = req
        self.bus.publish("payment.requested", payer,
                         {"request_id": req.request_id, "requester": requester,
                          "amount": str(amount)})
        return req

    def approve_request(self, request_id: str, idempotency_key: str | None = None) -> Payment:
        req = self.requests.get(request_id)
        if req is None:
            raise KeyError(f"unknown request: {request_id}")
        if req.status != "pending":
            raise ValueError(f"request {request_id} is already {req.status}")
        payment = self.send(req.payer, req.requester, req.amount,
                            note=req.note, idempotency_key=idempotency_key)
        req.status = "paid"
        return payment

    def decline_request(self, request_id: str) -> MoneyRequest:
        req = self.requests.get(request_id)
        if req is None:
            raise KeyError(f"unknown request: {request_id}")
        if req.status != "pending":
            raise ValueError(f"request {request_id} is already {req.status}")
        req.status = "declined"
        return req

    def refund(self, payment_id: str) -> Payment:
        payment = self.payments.get(payment_id)
        if payment is None:
            raise KeyError(f"unknown payment: {payment_id}")
        if payment.status != "completed":
            raise ValueError(f"payment {payment_id} is {payment.status}, cannot refund")
        self.ledger.transfer(payment.recipient, payment.sender, payment.amount,
                             reference=f"refund:{payment_id}")
        payment.status = "refunded"
        self._invalidate_balance(payment.sender, payment.recipient)
        self.bus.publish("payment.refunded", payment.sender,
                         {"payment_id": payment_id, "amount": str(payment.amount)})
        self.compliance.record("payment.refunded", {
            "payment_id": payment_id, "amount": str(payment.amount)})
        self.obs.count("payments.refunded")
        return payment
