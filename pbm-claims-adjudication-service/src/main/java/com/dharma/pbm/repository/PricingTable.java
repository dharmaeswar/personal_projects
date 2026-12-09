package com.dharma.pbm.repository;

import java.math.BigDecimal;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Component;

/**
 * Seeded drug-pricing table (NDC -&gt; unit price). Synthetic demo data only.
 * In a production PBM this is fed by the drug-pricing feed; here the values are
 * fixed so the adjudication rules are deterministic and testable.
 */
@Component
public class PricingTable {

    private static final Map<String, BigDecimal> PRICES = Map.of(
            "00093005301", new BigDecimal("4.20"),   // Metformin 500mg
            "00071015523", new BigDecimal("8.75"),   // Lisinopril 10mg
            "00093011701", new BigDecimal("12.50"),  // Amoxicillin 250mg
            "00071015640", new BigDecimal("6.30")    // Atorvastatin 20mg
    );

    public Optional<BigDecimal> unitPriceFor(String ndc) {
        return Optional.ofNullable(PRICES.get(ndc));
    }
}
