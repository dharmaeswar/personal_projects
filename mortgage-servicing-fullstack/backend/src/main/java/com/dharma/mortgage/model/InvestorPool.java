package com.dharma.mortgage.model;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * One investor pool: a slice of the serviced loan book grouped by rate band.
 * All figures are computed from the live loan book each time they are read —
 * nothing is stored — so the pool view can never go stale against the loans.
 * Money is BigDecimal, scale 2; rates are BigDecimal, scale 4.
 */
public class InvestorPool {
    public static final String PRIME_ID = "prime";
    public static final String NEAR_PRIME_ID = "near-prime";
    public static final String HIGH_YIELD_ID = "high-yield";

    private final String id;
    private final String name;
    private final int loanCount;
    private final BigDecimal totalPrincipal;
    private final BigDecimal weightedAvgRatePct;
    private final int delinquentCount;
    private final BigDecimal delinquencyRatePct;
    private final BigDecimal avgTermMonths;

    public InvestorPool(String id, String name, int loanCount, BigDecimal totalPrincipal,
                        BigDecimal weightedAvgRatePct, int delinquentCount,
                        BigDecimal delinquencyRatePct, BigDecimal avgTermMonths) {
        this.id = id;
        this.name = name;
        this.loanCount = loanCount;
        this.totalPrincipal = totalPrincipal.setScale(2, RoundingMode.HALF_UP);
        this.weightedAvgRatePct = weightedAvgRatePct.setScale(4, RoundingMode.HALF_UP);
        this.delinquentCount = delinquentCount;
        this.delinquencyRatePct = delinquencyRatePct.setScale(1, RoundingMode.HALF_UP);
        this.avgTermMonths = avgTermMonths.setScale(1, RoundingMode.HALF_UP);
    }

    public String getId() { return id; }
    public String getName() { return name; }
    public int getLoanCount() { return loanCount; }
    public BigDecimal getTotalPrincipal() { return totalPrincipal; }
    public BigDecimal getWeightedAvgRatePct() { return weightedAvgRatePct; }
    public int getDelinquentCount() { return delinquentCount; }
    public BigDecimal getDelinquencyRatePct() { return delinquencyRatePct; }
    public BigDecimal getAvgTermMonths() { return avgTermMonths; }
}
