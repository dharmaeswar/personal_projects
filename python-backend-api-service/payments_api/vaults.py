"""Strategy-vault accounting module (added Dec 17, 2026).

Built for the Gauntlet — Software Engineer (Early Career) role
(Lever 2e8b0930-3890-444d-8bce-ff30228f9565): backend services and data
pipelines behind vault-style financial products. Implements the
accounting core of a multi-strategy vault: deposits/withdrawals priced
at net asset value (NAV) per share, management/performance fee accrual,
target-allocation rebalance checks, and a reconciliation pipeline that
compares the internal ledger against an external position feed.

Synthetic data only. The external feed is an in-memory list standing in
for a custodian/protocol integration; this is NOT a blockchain client,
does not call any chain, protocol, or smart contract, and makes no
claim of onchain/DeFi experience.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Vault:
    name: str
    total_assets: float = 0.0          # USD value of holdings
    shares_outstanding: float = 0.0
    high_water_mark: float = 1.0       # NAV/share at last performance fee
    mgmt_fee_annual: float = 0.02      # 2%
    perf_fee: float = 0.20             # 20% above high-water mark
    positions: dict = field(default_factory=dict)   # strategy -> USD
    targets: dict = field(default_factory=dict)     # strategy -> weight
    _seen_keys: dict = field(default_factory=dict)  # idempotency key -> receipt

    @property
    def nav_per_share(self) -> float:
        if self.shares_outstanding == 0:
            return 1.0
        return self.total_assets / self.shares_outstanding

    def deposit(self, amount: float, key: str) -> dict:
        if amount <= 0:
            raise ValueError("deposit amount must be positive")
        if key in self._seen_keys:            # exactly-once under redelivery
            return dict(self._seen_keys[key], duplicate=True)
        nav = self.nav_per_share
        shares = amount / nav
        self.total_assets += amount
        self.shares_outstanding += shares
        receipt = {"type": "deposit", "amount": amount, "shares": shares,
                   "nav": nav, "duplicate": False}
        self._seen_keys[key] = receipt
        return dict(receipt)

    def withdraw(self, shares: float, key: str) -> dict:
        if shares <= 0 or shares > self.shares_outstanding:
            raise ValueError("invalid share amount")
        if key in self._seen_keys:
            return dict(self._seen_keys[key], duplicate=True)
        nav = self.nav_per_share
        amount = shares * nav
        self.total_assets -= amount
        self.shares_outstanding -= shares
        receipt = {"type": "withdraw", "amount": amount, "shares": shares,
                   "nav": nav, "duplicate": False}
        self._seen_keys[key] = receipt
        return dict(receipt)

    def mark_to_market(self, positions: dict) -> float:
        """Replace holdings with a fresh valuation; return new NAV/share."""
        if any(v < 0 for v in positions.values()):
            raise ValueError("position values cannot be negative")
        self.positions = dict(positions)
        self.total_assets = sum(positions.values())
        return self.nav_per_share

    def accrue_fees(self, days: int) -> dict:
        """Accrue management fee for `days`; crystallize performance fee
        only on NAV gains above the high-water mark."""
        if days <= 0:
            raise ValueError("days must be positive")
        mgmt = self.total_assets * self.mgmt_fee_annual * days / 365.0
        nav = self.nav_per_share
        perf = 0.0
        if nav > self.high_water_mark and self.shares_outstanding:
            perf = (nav - self.high_water_mark) * self.shares_outstanding * self.perf_fee
            self.high_water_mark = nav
        total = mgmt + perf
        self.total_assets -= total
        return {"management_fee": mgmt, "performance_fee": perf, "total": total}

    def rebalance_plan(self, tolerance: float = 0.02) -> list:
        """Trades needed to bring strategy weights back to target;
        strategies inside `tolerance` are left alone (no churn)."""
        if not self.targets or self.total_assets == 0:
            return []
        if abs(sum(self.targets.values()) - 1.0) > 1e-9:
            raise ValueError("target weights must sum to 1")
        plan = []
        for strategy, weight in sorted(self.targets.items()):
            current = self.positions.get(strategy, 0.0)
            desired = weight * self.total_assets
            drift = abs(current / self.total_assets - weight)
            if drift > tolerance:
                plan.append({"strategy": strategy, "delta_usd": desired - current})
        return plan


def reconcile(ledger: dict, external_feed: list, tolerance_usd: float = 0.01) -> dict:
    """Data-pipeline reconciliation: compare internal ledger positions
    against an external feed of {strategy, value_usd} rows. Returns
    matched strategies and breaks (missing, extra, value mismatch)."""
    feed = {}
    for row in external_feed:                      # dedupe: last row wins
        feed[row["strategy"]] = row["value_usd"]
    matched, breaks = [], []
    for strategy, value in sorted(ledger.items()):
        if strategy not in feed:
            breaks.append({"strategy": strategy, "kind": "missing_in_feed",
                           "ledger": value, "feed": None})
        elif abs(feed[strategy] - value) > tolerance_usd:
            breaks.append({"strategy": strategy, "kind": "value_mismatch",
                           "ledger": value, "feed": feed[strategy]})
        else:
            matched.append(strategy)
    for strategy, value in sorted(feed.items()):
        if strategy not in ledger:
            breaks.append({"strategy": strategy, "kind": "extra_in_feed",
                           "ledger": None, "feed": value})
    return {"matched": matched, "breaks": breaks,
            "clean": not breaks}
