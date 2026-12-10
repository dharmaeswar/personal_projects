package com.dharma.telecom.order.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;
import java.util.Map;

/** Catalog pricing with promotions for checkout totals (synthetic demo data). */
public class PricingService {
    public record Line(String planCode, int quantity) {}
    public record Quote(BigDecimal subtotal, BigDecimal discount, BigDecimal total, String promotion) {}
    private final Map<String, BigDecimal> catalog;
    public PricingService(Map<String, BigDecimal> catalog) { this.catalog = Map.copyOf(catalog); }
    public Quote quote(List<Line> lines, String promotionCode) {
        if (lines == null || lines.isEmpty()) throw new IllegalArgumentException("lines required");
        BigDecimal subtotal = BigDecimal.ZERO;
        for (Line l : lines) {
            BigDecimal price = catalog.get(l.planCode());
            if (price == null) throw new IllegalArgumentException("unknown plan: " + l.planCode());
            if (l.quantity() <= 0) throw new IllegalArgumentException("quantity must be positive");
            subtotal = subtotal.add(price.multiply(BigDecimal.valueOf(l.quantity())));
        }
        BigDecimal rate = switch (promotionCode == null ? "" : promotionCode) {
            case "SAVE10" -> new BigDecimal("0.10");
            case "SAVE20" -> subtotal.compareTo(new BigDecimal("200")) >= 0 ? new BigDecimal("0.20") : BigDecimal.ZERO;
            case "" -> BigDecimal.ZERO;
            default -> throw new IllegalArgumentException("unknown promotion: " + promotionCode);
        };
        BigDecimal discount = subtotal.multiply(rate).setScale(2, RoundingMode.HALF_UP);
        return new Quote(subtotal.setScale(2, RoundingMode.HALF_UP), discount,
                subtotal.subtract(discount).setScale(2, RoundingMode.HALF_UP),
                rate.signum() == 0 ? null : promotionCode);
    }
}
