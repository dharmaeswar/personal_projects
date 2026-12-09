package com.dharma.banking.pharmacy;

import java.time.Instant;
import java.util.UUID;

/**
 * One entry in a dispensing order's audit log: written in the same step as
 * the state change it describes, append-only, never edited afterwards. It
 * models the publish contract a Kafka producer would drain (same order id as
 * the key, so one order's events stay in write order); no broker is involved.
 */
public class DispensingOrderEvent {
    private final String id;
    private final String type;
    private final String orderId;
    private final String summary;
    private final Instant createdAt;

    public DispensingOrderEvent(String type, String orderId, String summary) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.orderId = orderId;
        this.summary = summary;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public String getOrderId() { return orderId; }
    public String getSummary() { return summary; }
    public Instant getCreatedAt() { return createdAt; }

    /** Ordering key: every event for one order shares the order id. */
    public String partitionKey() { return orderId; }
}
