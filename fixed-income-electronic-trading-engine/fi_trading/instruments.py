"""Fixed-income instruments (US Treasuries, rates, LATAM, FX desks)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FixedIncomeInstrument:
    """One tradable fixed-income instrument.

    Prices are quoted as a percentage of par (e.g. 99.50). Quantities
    are face value in millions.
    """

    symbol: str
    name: str
    product: str  # e.g. "US Treasury", "US Linear Rates", "LATAM", "FX"
    coupon: float  # annual coupon in percent; 0 for bills
    maturity_years: float
    tick_size: float = 0.01  # minimum price increment, in price points

    def is_valid_price(self, price: float) -> bool:
        """Price must be positive and on a tick multiple."""
        if price <= 0:
            return False
        steps = round(price / self.tick_size)
        return abs(steps * self.tick_size - price) < 1e-9

    def accrued_days(self, days_held: int) -> float:
        """Simple accrued interest in price points for a holding period."""
        return self.coupon / 360.0 * days_held


# Seeded desk universe used by the demo and the tests.
DESK_UNIVERSE = [
    FixedIncomeInstrument("UST-2Y", "US Treasury 2-Year Note", "US Treasuries", 4.25, 2.0),
    FixedIncomeInstrument("UST-5Y", "US Treasury 5-Year Note", "US Treasuries", 4.00, 5.0),
    FixedIncomeInstrument("UST-10Y", "US Treasury 10-Year Note", "US Treasuries", 4.50, 10.0),
    FixedIncomeInstrument("UST-30Y", "US Treasury 30-Year Bond", "US Treasuries", 4.75, 30.0),
    FixedIncomeInstrument("SOFR-3M", "SOFR 3-Month Swap", "US Linear Rates", 0.0, 0.25, tick_size=0.005),
    FixedIncomeInstrument("BRL-5Y", "Brazil 5-Year Local Bond", "LATAM", 10.50, 5.0),
]
