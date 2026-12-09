package com.dharma.pbm.events;

import java.time.Instant;

/** One claim event, shaped exactly as the Kafka record it maps to. */
public class ClaimEvent {

    private final String topic;
    private final String claimId;
    private final String eventType;
    private final String status;
    private final Instant occurredAt;

    public ClaimEvent(String topic, String claimId, String eventType, String status) {
        this.topic = topic;
        this.claimId = claimId;
        this.eventType = eventType;
        this.status = status;
        this.occurredAt = Instant.now();
    }

    public String getTopic() { return topic; }
    public String getClaimId() { return claimId; }
    public String getEventType() { return eventType; }
    public String getStatus() { return status; }
    public Instant getOccurredAt() { return occurredAt; }
}
