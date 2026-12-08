package com.dharma.mortgage.model;

/** Lifecycle of a settlement instruction: pending until settled or failed. */
public enum SettlementStatus {
    PENDING,
    SETTLED,
    FAILED
}
