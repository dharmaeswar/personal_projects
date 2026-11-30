"""Portfolio loading and aggregate risk statistics."""

from __future__ import annotations

import csv

from .bonds import Bond

SECTORS = ("Treasury", "Investment Grade Corporate", "Agency MBS",
           "Municipal")


def load_portfolio(path):
    """Load bonds from a CSV with id, sector, face, coupon, maturity_years,
    spread_bp columns."""
    bonds = []
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            bonds.append(Bond(
                bond_id=row["id"],
                sector=row["sector"],
                face=float(row["face"]),
                coupon=float(row["coupon"]),
                maturity_years=float(row["maturity_years"]),
                spread_bp=float(row.get("spread_bp") or 0.0),
            ))
    if not bonds:
        raise ValueError("portfolio file contains no bonds")
    return bonds


class Portfolio:
    """A book of bonds with aggregate risk numbers off one curve."""

    def __init__(self, bonds):
        if not bonds:
            raise ValueError("portfolio needs at least one bond")
        self.bonds = list(bonds)

    def market_value(self, curve):
        return sum(b.market_value(curve) for b in self.bonds)

    def aggregate_duration(self, curve):
        """Market-value-weighted effective duration."""
        mv = self.market_value(curve)
        total = sum(b.effective_duration(curve) * b.market_value(curve)
                    for b in self.bonds)
        return total / mv

    def aggregate_dv01(self, curve):
        return sum(b.dv01(curve) for b in self.bonds)

    def sector_breakdown(self, curve):
        """Market value, weight and DV01 per sector."""
        mv = self.market_value(curve)
        out = {}
        for b in self.bonds:
            entry = out.setdefault(b.sector, {"market_value": 0.0,
                                              "dv01": 0.0, "count": 0})
            entry["market_value"] += b.market_value(curve)
            entry["dv01"] += b.dv01(curve)
            entry["count"] += 1
        for entry in out.values():
            entry["weight"] = entry["market_value"] / mv
        return out

    def key_rate_durations(self, curve):
        """Portfolio key-rate durations, market-value weighted."""
        mv = self.market_value(curve)
        totals = {}
        for b in self.bonds:
            weight = b.market_value(curve) / mv
            for bucket, value in b.key_rate_durations(curve).items():
                totals[bucket] = totals.get(bucket, 0.0) + weight * value
        return totals
