package com.dharma.storeops.tinyhomes;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Tiny Homes configurator quote logic (Dec 14, 2026 update for Home Depot
 * Software Engineer II, Tiny Homes Platform Engineering, Req200274).
 * Synthetic demo data only; no Home Depot affiliation or real pricing.
 * Pure service: validates a model + options selection and prices it
 * cent-exact with BigDecimal, so the REST layer and tests share one rule set.
 */
public class TinyHomeQuoteService {

    public record Model(String id, String name, int squareFeet, BigDecimal basePrice) {}
    public record Option(String id, String name, BigDecimal price, String requiresFoundation) {}
    public record Quote(String modelId, List<String> optionIds, BigDecimal subtotal,
                        BigDecimal deliveryEstimate, BigDecimal total, List<String> warnings) {}

    public static final Map<String, Model> MODELS = Map.of(
            "studio-240", new Model("studio-240", "Studio 240", 240, new BigDecimal("68500.00")),
            "loft-320", new Model("loft-320", "Loft 320", 320, new BigDecimal("84250.00")),
            "family-400", new Model("family-400", "Family 400", 400, new BigDecimal("99750.00")));

    public static final Map<String, Option> OPTIONS = Map.of(
            "solar-package", new Option("solar-package", "Solar package", new BigDecimal("8900.00"), null),
            "off-grid-water", new Option("off-grid-water", "Off-grid water", new BigDecimal("4200.00"), null),
            "deck", new Option("deck", "Deck", new BigDecimal("3650.50"), "permanent"),
            "loft-stairs", new Option("loft-stairs", "Loft stairs", new BigDecimal("1275.25"), null),
            "winter-insulation", new Option("winter-insulation", "Winter insulation", new BigDecimal("2980.00"), null));

    private static BigDecimal money(BigDecimal v) {
        return v.setScale(2, RoundingMode.HALF_UP);
    }

    /** Delivery estimate: $4.50 per mile, minimum $750, cent-exact. */
    public BigDecimal deliveryEstimate(int distanceMiles) {
        if (distanceMiles < 0) {
            throw new IllegalArgumentException("distanceMiles must be >= 0");
        }
        BigDecimal byMile = new BigDecimal("4.50").multiply(BigDecimal.valueOf(distanceMiles));
        return money(byMile.max(new BigDecimal("750.00")));
    }

    public Quote quote(String modelId, List<String> optionIds, String foundation, int distanceMiles) {
        Model model = MODELS.get(modelId);
        if (model == null) {
            throw new IllegalArgumentException("Unknown tiny home model: " + modelId);
        }
        if (foundation == null || !(foundation.equals("permanent") || foundation.equals("trailer"))) {
            throw new IllegalArgumentException("foundation must be 'permanent' or 'trailer'");
        }
        List<String> ids = optionIds == null ? List.of() : optionIds;
        if (ids.size() != ids.stream().distinct().count()) {
            throw new IllegalArgumentException("Duplicate options are not allowed");
        }
        BigDecimal subtotal = model.basePrice();
        List<String> warnings = new ArrayList<>();
        for (String id : ids) {
            Option option = OPTIONS.get(id);
            if (option == null) {
                throw new IllegalArgumentException("Unknown tiny home option: " + id);
            }
            if (option.requiresFoundation() != null
                    && !option.requiresFoundation().equals(foundation)) {
                throw new IllegalArgumentException(
                        option.name() + " requires a " + option.requiresFoundation() + " foundation");
            }
            subtotal = subtotal.add(option.price());
        }
        if (ids.contains("solar-package") && !ids.contains("winter-insulation")
                && model.squareFeet() >= 400) {
            warnings.add("Large model with solar but no winter insulation: check heating load.");
        }
        if (foundation.equals("trailer") && model.squareFeet() > 320) {
            warnings.add("Trailer foundation over 320 sq ft: confirm towing weight limits.");
        }
        BigDecimal delivery = deliveryEstimate(distanceMiles);
        return new Quote(modelId, List.copyOf(ids), money(subtotal), delivery,
                money(subtotal.add(delivery)), List.copyOf(warnings));
    }
}
