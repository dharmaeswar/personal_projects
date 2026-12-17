"""Client deal pricing strategy: acceptance-agreement constructs and business cases.

Synthetic, deterministic. A deal offers a merchant/PSP an incentive
(bps of volume, tiered by committed volume) in exchange for acceptance
commitments; the business case compares incremental network revenue
against incentive cost over a multi-year horizon (NPV), and routes the
deal to an approval tier by incentive size.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")

def money(v): return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)

@dataclass(frozen=True)
class Tier:
    min_annual_volume: Decimal
    incentive_bps: Decimal

@dataclass(frozen=True)
class Deal:
    client: str
    years: int
    base_annual_volume: Decimal
    growth_rate: Decimal          # per year, e.g. 0.08
    revenue_bps: Decimal          # network revenue per $ volume
    tiers: tuple                  # tuple[Tier], ascending volume
    upfront_incentive: Decimal = Decimal("0")

    def __post_init__(self):
        if self.years <= 0: raise ValueError("years must be positive")
        if self.base_annual_volume < 0: raise ValueError("volume must not be negative")
        if not self.tiers: raise ValueError("at least one tier required")

    def incentive_bps_for(self, volume: Decimal) -> Decimal:
        bps = Decimal("0")
        for t in sorted(self.tiers, key=lambda x: x.min_annual_volume):
            if volume >= t.min_annual_volume: bps = t.incentive_bps
        return bps

@dataclass(frozen=True)
class YearCase:
    year: int; volume: Decimal; revenue: Decimal; incentive: Decimal; net: Decimal; incentive_bps: Decimal

def business_case(deal: Deal, discount_rate=Decimal("0.08")):
    rows, npv = [], -money(deal.upfront_incentive)
    volume = deal.base_annual_volume
    for y in range(1, deal.years + 1):
        if y > 1: volume = volume * (1 + deal.growth_rate)
        bps = deal.incentive_bps_for(volume)
        revenue = money(volume * deal.revenue_bps / Decimal(10000))
        incentive = money(volume * bps / Decimal(10000))
        net = revenue - incentive
        rows.append(YearCase(y, money(volume), revenue, incentive, net, bps))
        npv += net / (1 + discount_rate) ** y
    return rows, money(npv)

def approval_tier(total_incentive: Decimal) -> str:
    if total_incentive < Decimal("100000"): return "analyst"
    if total_incentive < Decimal("1000000"): return "director"
    if total_incentive < Decimal("10000000"): return "vp"
    return "executive"

def recommendation(deal: Deal) -> dict:
    rows, npv = business_case(deal)
    total_inc = sum(r.incentive for r in rows) + deal.upfront_incentive
    return {"client": deal.client, "npv": npv, "total_incentive": money(total_inc),
            "approval": approval_tier(total_inc),
            "decision": "approve" if npv > 0 else "renegotiate",
            "years": rows}
