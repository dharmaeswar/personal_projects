"""ABS research analytics: remittance, collateral, credit enhancement, spreads.

Added for Bank of America — Analyst/Associate, ABS Research Associate
(Job ID 26044974): securitized-products research across auto, credit card,
consumer loan, student loan, equipment and esoteric ABS — tracking
remittance data, borrower performance, credit enhancement, secondary spread
movements and relative value, with scenario / stress tests and a
publication-style summary.

All sector data is synthetic and seeded in code. No real deal, issuer,
borrower, or Bank of America data appears anywhere. Flags here are research
screens, not rating-agency actions or investment recommendations.
"""

from dataclasses import dataclass
from statistics import median


@dataclass
class AbsSector:
    name: str
    pool_balance: float          # current collateral balance ($)
    wac: float                   # weighted-average coupon (annual)
    bond_coupon: float           # weighted bond coupon (annual)
    servicing_fee: float         # annual servicing fee rate
    delinq_30: float             # 30-59 day delinquency (% of balance)
    delinq_60: float             # 60-89 day delinquency
    delinq_90_plus: float        # 90+ day delinquency
    cdr: float                   # annual conditional default rate
    cpr: float                   # annual conditional prepayment rate
    loss_severity: float         # loss given default (fraction)
    credit_enhancement: float    # CE as fraction of pool balance
    spread_bps: float            # secondary spread over benchmark (bp)
    spread_change_bps: float     # month-over-month spread move (bp)
    wal_years: float             # weighted-average life (years)
    new_issuance: float          # trailing-month new issuance ($)

    def validate(self):
        if self.pool_balance <= 0 or self.wal_years <= 0:
            raise ValueError("balance and WAL must be positive")
        for field in ("wac", "bond_coupon", "servicing_fee", "delinq_30",
                      "delinq_60", "delinq_90_plus", "cdr", "cpr",
                      "loss_severity", "credit_enhancement"):
            value = getattr(self, field)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{field} must be within [0, 1]")


def synthetic_remittance_snapshot():
    """Deterministic synthetic remittance snapshot across ABS sectors."""
    sectors = [
        AbsSector("Auto", 48e9, 0.071, 0.052, 0.010, 0.021, 0.009, 0.006,
                  0.018, 0.14, 0.45, 0.085, 92, -4, 2.1, 6.2e9),
        AbsSector("Credit Card", 62e9, 0.185, 0.055, 0.020, 0.018, 0.008,
                  0.007, 0.036, 0.18, 0.85, 0.120, 78, 3, 2.6, 4.8e9),
        AbsSector("Consumer Loan", 21e9, 0.112, 0.064, 0.012, 0.034, 0.016,
                  0.013, 0.052, 0.16, 0.80, 0.150, 165, 11, 1.9, 2.4e9),
        AbsSector("Student Loan", 17e9, 0.058, 0.049, 0.006, 0.041, 0.020,
                  0.026, 0.021, 0.07, 0.55, 0.110, 118, 6, 4.8, 0.9e9),
        AbsSector("Equipment", 14e9, 0.064, 0.051, 0.008, 0.012, 0.005,
                  0.004, 0.009, 0.09, 0.35, 0.075, 84, -2, 2.4, 1.7e9),
        AbsSector("Esoteric", 9e9, 0.079, 0.068, 0.009, 0.015, 0.006, 0.005,
                  0.014, 0.05, 0.60, 0.180, 210, 14, 5.2, 1.1e9),
    ]
    for sector in sectors:
        sector.validate()
    return sectors


def annualized_net_loss(sector):
    """Annualized net loss rate = CDR x loss severity."""
    return sector.cdr * sector.loss_severity


def excess_spread(sector):
    """Excess spread: collateral yield less bond coupon, fees, net losses."""
    return (sector.wac - sector.bond_coupon - sector.servicing_fee
            - annualized_net_loss(sector))


def delinquency_pipeline(sector):
    """Total 30+ delinquency and the late-stage share of that pipeline."""
    total = sector.delinq_30 + sector.delinq_60 + sector.delinq_90_plus
    late_share = sector.delinq_90_plus / total if total else 0.0
    return {"total_30_plus": total, "late_stage_share": late_share}


def expected_cumulative_loss(sector, cdr_multiplier=1.0):
    """Rough cumulative net loss over WAL at a (stressed) CDR."""
    return sector.cdr * cdr_multiplier * sector.loss_severity * sector.wal_years


def ce_coverage(sector, cdr_multiplier=1.0):
    """Credit enhancement divided by expected cumulative net loss."""
    expected = expected_cumulative_loss(sector, cdr_multiplier)
    return sector.credit_enhancement / expected if expected else float("inf")


def breakeven_cdr_multiple(sector):
    """CDR multiple at which cumulative losses exactly consume CE."""
    base = expected_cumulative_loss(sector)
    return sector.credit_enhancement / base if base else float("inf")


def spread_per_unit_loss(sector):
    """Spread (bp) earned per 1% of annualized net loss; relative value."""
    loss_pct = annualized_net_loss(sector) * 100.0
    return sector.spread_bps / loss_pct if loss_pct else float("inf")


def relative_value_screen(sectors):
    """Rank sectors cheap/rich vs the cross-sector median spread-per-loss."""
    ratios = {s.name: spread_per_unit_loss(s) for s in sectors}
    med = median(ratios.values())
    rows = []
    for sector in sectors:
        ratio = ratios[sector.name]
        flag = "cheap" if ratio > 1.15 * med else (
            "rich" if ratio < 0.85 * med else "fair")
        rows.append({"sector": sector.name, "spread_bps": sector.spread_bps,
                     "spread_change_bps": sector.spread_change_bps,
                     "spread_per_unit_loss": ratio, "flag": flag})
    return sorted(rows, key=lambda r: r["spread_per_unit_loss"], reverse=True)


# Macro stress: CDR multiplier and severity add-on by sector sensitivity.
MACRO_STRESS = {
    "Auto": (1.8, 0.05), "Credit Card": (1.6, 0.05),
    "Consumer Loan": (2.0, 0.05), "Student Loan": (1.5, 0.05),
    "Equipment": (1.7, 0.10), "Esoteric": (1.9, 0.10),
}


def macro_stress(sector):
    """Stress collateral losses; flag where CE coverage thins below 1.5x."""
    multiplier, severity_addon = MACRO_STRESS.get(sector.name, (1.75, 0.05))
    stressed = AbsSector(**{**sector.__dict__,
                            "cdr": min(sector.cdr * multiplier, 1.0),
                            "loss_severity": min(
                                sector.loss_severity + severity_addon, 1.0)})
    coverage = ce_coverage(stressed)
    return {"sector": sector.name, "cdr_multiplier": multiplier,
            "stressed_net_loss": annualized_net_loss(stressed),
            "stressed_ce_coverage": coverage,
            "surveillance_flag": coverage < 1.5}


def sector_report(sector):
    pipeline = delinquency_pipeline(sector)
    return {"sector": sector.name,
            "annualized_net_loss": annualized_net_loss(sector),
            "excess_spread": excess_spread(sector),
            "total_30_plus_delinq": pipeline["total_30_plus"],
            "late_stage_share": pipeline["late_stage_share"],
            "ce_coverage": ce_coverage(sector),
            "breakeven_cdr_multiple": breakeven_cdr_multiple(sector),
            "new_issuance": sector.new_issuance}


def publication_summary(sectors):
    """Weekly/monthly publication-style lines: movers, flags, issuance."""
    lines = ["ABS Research — synthetic remittance snapshot"]
    widest = max(sectors, key=lambda s: s.spread_change_bps)
    tightest = min(sectors, key=lambda s: s.spread_change_bps)
    lines.append(
        f"Spreads: {widest.name} widest mover "
        f"({widest.spread_change_bps:+.0f}bp to {widest.spread_bps:.0f}bp); "
        f"{tightest.name} tightest "
        f"({tightest.spread_change_bps:+.0f}bp to {tightest.spread_bps:.0f}bp).")
    for row in relative_value_screen(sectors):
        lines.append(
            f"{row['sector']}: {row['spread_bps']:.0f}bp, "
            f"{row['spread_per_unit_loss']:.1f}bp per 1% net loss — "
            f"{row['flag']} on relative value.")
    flagged = [macro_stress(s)["sector"] for s in sectors
               if macro_stress(s)["surveillance_flag"]]
    lines.append("Macro-stress surveillance flags: "
                 + (", ".join(flagged) if flagged else "none") + ".")
    total_issuance = sum(s.new_issuance for s in sectors)
    lines.append(f"Trailing-month new issuance: ${total_issuance / 1e9:.1f}bn "
                 f"across {len(sectors)} sectors.")
    return lines
