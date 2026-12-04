"""Money helpers: all money is integer cents; Decimal only at the boundary."""
from decimal import Decimal, ROUND_HALF_UP


def to_cents(dollars) -> int:
    """Convert a dollar amount (str/float/Decimal) to integer cents."""
    return int((Decimal(str(dollars)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_cents(cents: int) -> str:
    """Format integer cents as a dollar string, e.g. 1234 -> '$12.34'."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100}.{cents % 100:02d}"
