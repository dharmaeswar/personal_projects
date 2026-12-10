package com.dharma.storeops.common;

import com.dharma.storeops.model.OrderLine;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;

/**
 * Reusable money arithmetic shared by order, inventory-valuation, and
 * reporting code paths. All amounts are {@link BigDecimal} at scale 2 with
 * HALF_UP rounding, so every service rounds the same way instead of each
 * module re-implementing (and drifting on) its own total logic.
 */
public final class MoneyTotals {

    private MoneyTotals() {
    }

    /** Normalizes an amount to cents (scale 2, HALF_UP); null becomes 0.00. */
    public static BigDecimal cents(BigDecimal amount) {
        if (amount == null) {
            return BigDecimal.ZERO.setScale(2);
        }
        return amount.setScale(2, RoundingMode.HALF_UP);
    }

    /** Extended price for one line: unit price times quantity, in cents. */
    public static BigDecimal lineTotal(BigDecimal unitPrice, int quantity) {
        if (quantity < 0) {
            throw new IllegalArgumentException("quantity must not be negative: " + quantity);
        }
        return cents(cents(unitPrice).multiply(BigDecimal.valueOf(quantity)));
    }

    /** Sum of every order line's extended price, in cents; empty is 0.00. */
    public static BigDecimal orderTotal(List<OrderLine> lines) {
        BigDecimal total = BigDecimal.ZERO;
        if (lines != null) {
            for (OrderLine line : lines) {
                total = total.add(lineTotal(line.getUnitPrice(), line.getQuantity()));
            }
        }
        return cents(total);
    }
}
