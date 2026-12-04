package com.dharma.banking.model;

import java.time.Instant;
import java.util.UUID;

/**
 * One entry in the transactional outbox: a domain event written in the same step as
 * the state change it describes, so a downstream consumer (clearing, fraud checks,
 * notifications) can never miss it. This is an in-process outbox log, not a broker:
 * it models the publish contract a Kafka producer would drain, without claiming a
 * Kafka deployment. Events are append-only and never edited after they are written.
 */
public class PaymentEvent {
    private final String id;
    private final String type;
    private final String paymentId;
    private final String summary;
    private final Instant createdAt;

    public PaymentEvent(String type, String paymentId, String summary) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.paymentId = paymentId;
        this.summary = summary;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public String getPaymentId() { return paymentId; }
    public String getSummary() { return summary; }
    public Instant getCreatedAt() { return createdAt; }
}
