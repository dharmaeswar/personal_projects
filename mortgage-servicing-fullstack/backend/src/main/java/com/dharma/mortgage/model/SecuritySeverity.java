package com.dharma.mortgage.model;

/** Triage severity for a security event. CRITICAL is reserved for active compromise signals, not routine failures. */
public enum SecuritySeverity {
    LOW,
    MEDIUM,
    HIGH,
    CRITICAL
}
