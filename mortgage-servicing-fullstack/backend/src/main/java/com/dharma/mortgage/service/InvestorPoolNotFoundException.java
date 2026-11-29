package com.dharma.mortgage.service;

/** Thrown when a caller names an investor pool id that does not exist. */
public class InvestorPoolNotFoundException extends RuntimeException {
    public InvestorPoolNotFoundException(String poolId) {
        super("Investor pool not found: " + poolId);
    }
}
