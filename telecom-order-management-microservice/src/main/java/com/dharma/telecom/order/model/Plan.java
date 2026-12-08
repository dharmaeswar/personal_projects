package com.dharma.telecom.order.model;

import java.math.BigDecimal;

/** A sellable plan from the catalog (the cache holds these). */
public class Plan {
    private final String planCode;
    private final String name;
    private final BigDecimal monthlyPrice;
    private final boolean active;

    public Plan(String planCode, String name, BigDecimal monthlyPrice, boolean active) {
        this.planCode = planCode;
        this.name = name;
        this.monthlyPrice = monthlyPrice;
        this.active = active;
    }

    public String getPlanCode() {
        return planCode;
    }

    public String getName() {
        return name;
    }

    public BigDecimal getMonthlyPrice() {
        return monthlyPrice;
    }

    public boolean isActive() {
        return active;
    }
}
