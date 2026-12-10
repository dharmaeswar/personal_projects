package com.dharma.storeops;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.dharma.storeops.common.MoneyTotals;
import com.dharma.storeops.model.OrderLine;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/**
 * Behavior specs for the shared MoneyTotals library, written in
 * given/when/then form so the expected behavior reads as documentation.
 */
class MoneyTotalsBehaviorTest {

    @Test
    @DisplayName("Given order lines, when totaled, then the sum is exact to the cent")
    void givenLines_whenTotaled_thenExactCents() {
        List<OrderLine> lines = List.of(
                new OrderLine("SKU-1", 3, new BigDecimal("12.99")),
                new OrderLine("SKU-2", 2, new BigDecimal("4.50")));
        assertEquals(new BigDecimal("47.97"), MoneyTotals.orderTotal(lines));
    }

    @Test
    @DisplayName("Given no lines, when totaled, then the total is 0.00")
    void givenNoLines_whenTotaled_thenZero() {
        assertEquals(new BigDecimal("0.00"), MoneyTotals.orderTotal(List.of()));
        assertEquals(new BigDecimal("0.00"), MoneyTotals.orderTotal(null));
    }

    @Test
    @DisplayName("Given a price with sub-cent digits, when extended, then it rounds HALF_UP")
    void givenSubCentPrice_whenExtended_thenRoundsHalfUp() {
        assertEquals(new BigDecimal("10.01"),
                MoneyTotals.lineTotal(new BigDecimal("10.005"), 1));
        assertEquals(new BigDecimal("0.00"), MoneyTotals.cents(null));
    }

    @Test
    @DisplayName("Given a negative quantity, when extended, then it is rejected")
    void givenNegativeQuantity_whenExtended_thenRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> MoneyTotals.lineTotal(new BigDecimal("9.99"), -1));
    }
}
