"""Inventory exposure and P&L attribution for a fixed-income ETF desk book.

The desk holds an inventory of bonds (the ETF creation-unit basket and
any residual positions left over from voice trades).  This module
answers the desk's daily questions: how big is the book and where is it
concentrated, how much rate risk (DV01) does it carry, how much P&L
came from carry versus price moves, and how much more of a position
fits inside the desk's DV01 limit.

All inputs are plain numbers.  Prices are clean prices per 100 par;
DV01 is the dollar P&L of a 1bp parallel rate move on that position.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class InventoryPosition:
    name: str
    sector: str        # e.g. "rates", "credit", "securitized", "agency"
    par: float         # par amount held
    prev_price: float  # clean price per 100 par at the previous close
    price: float       # clean price per 100 par now
    coupon: float      # annual coupon rate, in percent of par
    dv01: float        # $ P&L for a 1bp parallel rate move on this position


def position_value(position):
    """Current market value of one inventory position."""
    if position.par < 0:
        raise ValueError("par must not be negative")
    return position.par * position.price / 100.0


def inventory_value(positions):
    """Total market value of the inventory book."""
    if not positions:
        raise ValueError("positions must not be empty")
    return sum(position_value(p) for p in positions)


def total_dv01(positions):
    """Total DV01 of the book in dollars per basis point."""
    if not positions:
        raise ValueError("positions must not be empty")
    return sum(p.dv01 for p in positions)


def sector_exposure(positions):
    """Market value, share and DV01 per sector.

    Returns {sector: {"value": $, "share_pct": %, "dv01": $}}.
    """
    total = inventory_value(positions)
    out = {}
    for p in positions:
        slot = out.setdefault(p.sector, {"value": 0.0, "dv01": 0.0})
        slot["value"] += position_value(p)
        slot["dv01"] += p.dv01
    for slot in out.values():
        slot["value"] = round(slot["value"], 2)
        slot["share_pct"] = round(slot["value"] / total * 100.0, 2)
        slot["dv01"] = round(slot["dv01"], 2)
    return out


def concentration(positions):
    """Concentration of the book: HHI and the largest single position.

    HHI is the sum of squared value shares (0..1); 1.0 means the whole
    book is one position.  Returns {"hhi", "largest_name",
    "largest_share_pct"}.
    """
    total = inventory_value(positions)
    shares = [(p.name, position_value(p) / total) for p in positions]
    hhi = sum(s * s for _, s in shares)
    name, largest = max(shares, key=lambda item: item[1])
    return {
        "hhi": round(hhi, 4),
        "largest_name": name,
        "largest_share_pct": round(largest * 100.0, 2),
    }


def pnl_attribution(positions, days=1):
    """Split P&L into carry and mark-to-market over `days` days.

    Carry is coupon accrued on par (actual/360).  Mark P&L is the price
    move since the previous close on the same par.  Returns
    {"positions": [{name, carry, mark, total}], "carry", "mark",
    "total"} with dollar amounts rounded to cents.
    """
    if not positions:
        raise ValueError("positions must not be empty")
    if days < 0:
        raise ValueError("days must not be negative")
    rows = []
    carry_total = 0.0
    mark_total = 0.0
    for p in positions:
        carry = p.par * p.coupon / 100.0 * days / 360.0
        mark = p.par * (p.price - p.prev_price) / 100.0
        rows.append({
            "name": p.name,
            "carry": round(carry, 2),
            "mark": round(mark, 2),
            "total": round(carry + mark, 2),
        })
        carry_total += carry
        mark_total += mark
    return {
        "positions": rows,
        "carry": round(carry_total, 2),
        "mark": round(mark_total, 2),
        "total": round(carry_total + mark_total, 2),
    }


def size_check(positions, dv01_limit):
    """Check the book against a DV01 limit and size a new position.

    Returns {"total_dv01", "limit", "utilization_pct", "headroom",
    "breach"}.  Headroom is the DV01 room left (negative when the
    limit is breached).  `max_additional_par(dv01_per_par)` on the
    result is not included: use `max_additional_par` below with the
    headroom and the candidate bond's DV01 per $1 of par.
    """
    if dv01_limit <= 0:
        raise ValueError("dv01_limit must be positive")
    total = total_dv01(positions)
    headroom = dv01_limit - total
    return {
        "total_dv01": round(total, 2),
        "limit": dv01_limit,
        "utilization_pct": round(total / dv01_limit * 100.0, 2),
        "headroom": round(headroom, 2),
        "breach": total > dv01_limit,
    }


def max_additional_par(headroom_dv01, dv01_per_par):
    """Largest extra par of a bond that fits inside DV01 headroom.

    dv01_per_par is the candidate bond's DV01 per $1 of par.  Returns
    0 when there is no headroom.
    """
    if dv01_per_par <= 0:
        raise ValueError("dv01_per_par must be positive")
    if headroom_dv01 <= 0:
        return 0.0
    return round(headroom_dv01 / dv01_per_par, 2)
