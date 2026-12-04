"""Financing optimization across counterparties and trading entities.

Given a set of borrow needs (per security) and a set of counterparties each
offering a fee, a lendable supply cap, and an entity-level exposure cap,
allocate borrows to minimize total annual borrow cost. The solver is a
greedy cheapest-first allocation with caps; it is exact here because costs
are linear in the amount borrowed from each counterparty (no fixed charges
or tiered pricing inside one counterparty).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Counterparty:
    name: str
    fee_bps: float                 # borrow fee, bps/year
    max_supply: float              # max lendable market value ($)
    entity: str = "default"        # trading entity this counterparty serves
    entity_cap: float = float("inf")  # max total financed via this entity ($)


@dataclass
class BorrowNeed:
    symbol: str
    market_value: float            # amount to borrow ($)
    entity: str = "default"


@dataclass
class Allocation:
    symbol: str
    counterparty: str
    entity: str
    amount: float
    fee_bps: float

    @property
    def annual_cost(self) -> float:
        return self.amount * (self.fee_bps / 10_000.0)


class FinancingOptimizer:
    def __init__(self, counterparties: list[Counterparty]):
        self.counterparties = sorted(counterparties, key=lambda c: c.fee_bps)

    def optimize(self, needs: list[BorrowNeed]) -> dict:
        """Greedy cheapest-first allocation.

        Returns {"allocations": [Allocation], "total_cost": float,
        "unfilled": {symbol: amount}, "entity_usage": {entity: amount}}.
        """
        remaining_supply = {c.name: c.max_supply for c in self.counterparties}
        entity_usage: dict[str, float] = {}
        allocations: list[Allocation] = []
        unfilled: dict[str, float] = {}

        for need in needs:
            remaining = need.market_value
            for cp in self.counterparties:
                if remaining <= 0:
                    break
                if cp.entity != need.entity:
                    continue
                room = min(remaining_supply[cp.name],
                           cp.entity_cap - entity_usage.get(cp.entity, 0.0))
                if room <= 0:
                    continue
                take = min(remaining, room)
                allocations.append(Allocation(need.symbol, cp.name, cp.entity,
                                              take, cp.fee_bps))
                remaining_supply[cp.name] -= take
                entity_usage[cp.entity] = entity_usage.get(cp.entity, 0.0) + take
                remaining -= take
            if remaining > 0:
                unfilled[need.symbol] = remaining

        return {
            "allocations": allocations,
            "total_cost": sum(a.annual_cost for a in allocations),
            "unfilled": unfilled,
            "entity_usage": entity_usage,
        }


def optimize_financing(needs: list[BorrowNeed],
                       counterparties: list[Counterparty]) -> dict:
    return FinancingOptimizer(counterparties).optimize(needs)
