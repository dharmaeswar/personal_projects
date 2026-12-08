package com.dharma.storeops.model;

import java.time.Instant;

/**
 * One domain event. The service appends these to an in-memory log and exposes
 * them at GET /api/events; in a production deployment a Kafka producer would
 * publish the same payloads to a topic (see README "Event-driven seam").
 */
public class DomainEvent {
    private long sequence;
    private String type;
    private String entityId;
    private String summary;
    private Instant occurredAt;

    public DomainEvent() {
    }

    public DomainEvent(long sequence, String type, String entityId, String summary, Instant occurredAt) {
        this.sequence = sequence;
        this.type = type;
        this.entityId = entityId;
        this.summary = summary;
        this.occurredAt = occurredAt;
    }

    public long getSequence() { return sequence; }
    public void setSequence(long sequence) { this.sequence = sequence; }
    public String getType() { return type; }
    public void setType(String type) { this.type = type; }
    public String getEntityId() { return entityId; }
    public void setEntityId(String entityId) { this.entityId = entityId; }
    public String getSummary() { return summary; }
    public void setSummary(String summary) { this.summary = summary; }
    public Instant getOccurredAt() { return occurredAt; }
    public void setOccurredAt(Instant occurredAt) { this.occurredAt = occurredAt; }
}
