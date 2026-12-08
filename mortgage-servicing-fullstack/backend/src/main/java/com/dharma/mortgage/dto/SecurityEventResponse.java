package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.SecurityEvent;
import com.dharma.mortgage.model.SecurityEventType;
import com.dharma.mortgage.model.SecuritySeverity;
import java.time.Instant;

public class SecurityEventResponse {
    private final String id;
    private final SecurityEventType type;
    private final SecuritySeverity severity;
    private final String source;
    private final String detail;
    private final Instant occurredAt;
    private final boolean acknowledged;

    public SecurityEventResponse(SecurityEvent event) {
        this.id = event.getId();
        this.type = event.getType();
        this.severity = event.getSeverity();
        this.source = event.getSource();
        this.detail = event.getDetail();
        this.occurredAt = event.getOccurredAt();
        this.acknowledged = event.isAcknowledged();
    }

    public String getId() { return id; }
    public SecurityEventType getType() { return type; }
    public SecuritySeverity getSeverity() { return severity; }
    public String getSource() { return source; }
    public String getDetail() { return detail; }
    public Instant getOccurredAt() { return occurredAt; }
    public boolean isAcknowledged() { return acknowledged; }
}
