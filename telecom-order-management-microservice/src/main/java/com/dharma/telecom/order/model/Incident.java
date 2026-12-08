package com.dharma.telecom.order.model;

import java.time.Instant;
import java.util.UUID;

/** One triage record: a failed order, its classified cause, and its severity. */
public class Incident {
    private final String id;
    private final String orderId;
    private final FailureType failureType;
    private final String detail;
    private final String severity;
    private final Instant createdAt;
    private boolean resolved;
    private String resolutionNote;

    public Incident(String orderId, FailureType failureType, String detail) {
        this.id = UUID.randomUUID().toString();
        this.orderId = orderId;
        this.failureType = failureType;
        this.detail = detail;
        this.severity = severityFor(failureType);
        this.createdAt = Instant.now();
        this.resolved = false;
    }

    /** Severity follows the failure type: downstream outages are P1, validation P3. */
    static String severityFor(FailureType type) {
        return switch (type) {
            case DOWNSTREAM_5XX, CIRCUIT_OPEN -> "P1";
            case DOWNSTREAM_TIMEOUT -> "P2";
            case VALIDATION, DUPLICATE -> "P3";
        };
    }

    public String getId() {
        return id;
    }

    public String getOrderId() {
        return orderId;
    }

    public FailureType getFailureType() {
        return failureType;
    }

    public String getDetail() {
        return detail;
    }

    public String getSeverity() {
        return severity;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public boolean isResolved() {
        return resolved;
    }

    public String getResolutionNote() {
        return resolutionNote;
    }

    public void resolve(String note) {
        this.resolved = true;
        this.resolutionNote = note;
    }
}
