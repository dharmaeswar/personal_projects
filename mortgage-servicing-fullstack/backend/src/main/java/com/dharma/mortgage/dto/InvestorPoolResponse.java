package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.InvestorPool;
import java.math.BigDecimal;

public class InvestorPoolResponse {
    private final String id;
    private final String name;
    private final int loanCount;
    private final BigDecimal totalPrincipal;
    private final BigDecimal weightedAvgRatePct;
    private final int delinquentCount;
    private final BigDecimal delinquencyRatePct;
    private final BigDecimal avgTermMonths;

    public InvestorPoolResponse(InvestorPool pool) {
        this.id = pool.getId();
        this.name = pool.getName();
        this.loanCount = pool.getLoanCount();
        this.totalPrincipal = pool.getTotalPrincipal();
        this.weightedAvgRatePct = pool.getWeightedAvgRatePct();
        this.delinquentCount = pool.getDelinquentCount();
        this.delinquencyRatePct = pool.getDelinquencyRatePct();
        this.avgTermMonths = pool.getAvgTermMonths();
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
