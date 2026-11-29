"""Trade surveillance checks: fat-finger, stale quote, self-trade, wash."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str  # "LOW", "MEDIUM", "HIGH"
    detail: str


class Surveillance:
    """Rule-based checks run on orders, quotes and trades before they
    reach the book or after execution. Thresholds are parameters, not
    hard-coded facts about any market.
    """

    def __init__(self, fat_finger_price_bps: float = 500.0,
                 fat_finger_size_multiple: float = 10.0,
                 stale_after_ms: int = 5_000):
        self.fat_finger_price_bps = fat_finger_price_bps
        self.fat_finger_size_multiple = fat_finger_size_multiple
        self.stale_after_ms = stale_after_ms

    def check_order(self, symbol: str, side: str, price: float, quantity: int,
                    reference_price: float, avg_quantity: float) -> list[Finding]:
        """Pre-trade fat-finger checks against a reference price and the
        symbol's typical order size."""
        findings: list[Finding] = []
        if reference_price > 0:
            move_bps = abs(price - reference_price) / reference_price * 10_000
            if move_bps > self.fat_finger_price_bps:
                findings.append(Finding(
                    "FAT_FINGER_PRICE", "HIGH",
                    f"{symbol} {side} {quantity} @ {price}: {move_bps:.1f} bps away "
                    f"from reference {reference_price} (limit {self.fat_finger_price_bps:.0f} bps)"))
        if avg_quantity > 0 and quantity > self.fat_finger_size_multiple * avg_quantity:
            findings.append(Finding(
                "FAT_FINGER_SIZE", "HIGH",
                f"{symbol} {side} quantity {quantity} is "
                f"{quantity / avg_quantity:.1f}x the average {avg_quantity:.1f} "
                f"(limit {self.fat_finger_size_multiple:.0f}x)"))
        return findings

    def check_quote_stale(self, symbol: str, quote_age_ms: int) -> list[Finding]:
        if quote_age_ms > self.stale_after_ms:
            return [Finding("STALE_QUOTE", "MEDIUM",
                            f"{symbol} quote is {quote_age_ms} ms old "
                            f"(limit {self.stale_after_ms} ms)")]
        return []

    def check_self_trade(self, buy_account: str, sell_account: str,
                         trade_id: str) -> list[Finding]:
        if buy_account and buy_account == sell_account:
            return [Finding("SELF_TRADE", "MEDIUM",
                            f"trade {trade_id}: same account on both sides ({buy_account})")]
        return []

    def check_wash(self, account: str, buy_qty: int, sell_qty: int,
                   symbol: str, day: str) -> list[Finding]:
        """Matched buy and sell of the same size by one account in a day."""
        if buy_qty > 0 and buy_qty == sell_qty:
            return [Finding("WASH_TRADE_CANDIDATE", "MEDIUM",
                            f"{account} bought and sold {buy_qty} of {symbol} on {day} "
                            f"with no net position change")]
        return []
