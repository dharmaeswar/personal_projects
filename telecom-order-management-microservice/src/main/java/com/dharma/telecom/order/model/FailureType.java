package com.dharma.telecom.order.model;

/** How a failure is classified for triage — the same taxonomy the triage queue sorts by. */
public enum FailureType {
    VALIDATION,
    DOWNSTREAM_TIMEOUT,
    DOWNSTREAM_5XX,
    DUPLICATE,
    CIRCUIT_OPEN
}
