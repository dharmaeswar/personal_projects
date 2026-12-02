"""US Treasury yield-curve and rates-strategy research package."""

from .curve import (
    BENCHMARK_TENORS,
    curve_shape,
    fit_nelson_siegel,
    forward_rate,
    nelson_siegel_yield,
    par_yield_to_zero_curve,
)
from .positioning import momentum, rsi_like, technicals, zscore
from .supply import (
    SEEDED_AUCTIONS,
    auction_stats,
    supply_pressure_score,
    supply_verdict,
    tenor_supply,
)
from .trades import (
    build_trade_list,
    butterfly_signal,
    curve_trade_signal,
    relative_value_screen,
)

__all__ = [
    "BENCHMARK_TENORS",
    "SEEDED_AUCTIONS",
    "auction_stats",
    "build_trade_list",
    "butterfly_signal",
    "curve_shape",
    "curve_trade_signal",
    "fit_nelson_siegel",
    "forward_rate",
    "momentum",
    "nelson_siegel_yield",
    "par_yield_to_zero_curve",
    "relative_value_screen",
    "rsi_like",
    "supply_pressure_score",
    "supply_verdict",
    "technicals",
    "tenor_supply",
    "zscore",
]
