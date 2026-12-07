"""Credit index basis and relative-value signals for a credit ETF desk.

A credit index (CDX / iTraxx) trades as a single CDS-like instrument,
while its constituents trade as single-name CDS and as cash bonds.  The
cash-CDS basis is the cash bond spread minus the CDS spread for the same
name: a positive basis means the bond is cheap versus the CDS.  The index
basis is the same idea at index level — the index spread versus the
weighted constituent spreads — and the ETF-vs-index basis links the ETF
premium to the index basis, which is where the cross-asset relative-value
trade lives.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class IndexConstituent:
    name: str
    weight: float          # index weight, weights sum to 1
    cds_spread_bps: float  # single-name CDS spread, bps
    bond_spread_bps: float  # cash bond spread over the same curve, bps
    dv01: float            # DV01 per $1m notional


def cash_cds_basis_bps(cds_spread_bps, bond_spread_bps):
    """Cash-CDS basis: bond spread minus CDS spread, in bps.

    Positive means the cash bond is cheap relative to the CDS.
    """
    return round(bond_spread_bps - cds_spread_bps, 2)


def index_spread_bps(constituents):
    """Weight-averaged CDS spread of the index constituents, in bps."""
    if not constituents:
        raise ValueError("constituents must not be empty")
    total_weight = sum(c.weight for c in constituents)
    if abs(total_weight - 1.0) > 0.01:
        raise ValueError("constituent weights must sum to 1")
    return round(sum(c.weight * c.cds_spread_bps for c in constituents), 2)


def index_basis_bps(constituents, index_spread):
    """Index basis: index spread minus weighted constituent spread, bps.

    Positive means the index is wide (cheap) versus its constituents.
    """
    return round(index_spread - index_spread_bps(constituents), 2)


def basis_table(constituents):
    """Per-name cash-CDS basis plus the index-level summary."""
    rows = [
        {
            "name": c.name,
            "weight": c.weight,
            "cds_spread_bps": c.cds_spread_bps,
            "bond_spread_bps": c.bond_spread_bps,
            "basis_bps": cash_cds_basis_bps(c.cds_spread_bps, c.bond_spread_bps),
        }
        for c in constituents
    ]
    return rows


def etf_vs_index_basis_bps(etf_premium_bps, index_basis):
    """ETF premium net of the index basis, in bps.

    The ETF share and the index should move together; a premium that is
    wide while the index basis is narrow (or vice versa) is the
    cross-asset relative-value signal.
    """
    return round(etf_premium_bps - index_basis, 2)


def roll_cost_bps(old_index_spread, new_index_spread, months_to_roll=3):
    """Cost of rolling an index position to the next series, in bps.

    The roll pays the spread difference amortised over the months the
    new series runs before the next roll.
    """
    if months_to_roll <= 0:
        raise ValueError("months_to_roll must be positive")
    return round((new_index_spread - old_index_spread) / months_to_roll, 2)


def dv01_hedge_ratio(bond_dv01, index_dv01):
    """Index notional per $1 of bond notional for a DV01-neutral hedge."""
    if index_dv01 <= 0:
        raise ValueError("index_dv01 must be positive")
    return round(bond_dv01 / index_dv01, 4)


def basis_signal(basis_bps, threshold_bps=5.0):
    """LONG_BASIS when the basis is wide enough to buy, SHORT_BASIS when
    it is tight enough to sell, FLAT inside the threshold band."""
    if basis_bps > threshold_bps:
        return "LONG_BASIS"
    if basis_bps < -threshold_bps:
        return "SHORT_BASIS"
    return "FLAT"
