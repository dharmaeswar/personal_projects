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
    /** Account the event belongs to; also the ordering key (see partitionKey). */
    private final String accountId;
    private final String summary;
    private final Instant createdAt;

    public PaymentEvent(String type, String paymentId, String summary) {
        this(type, paymentId, null, summary);
    }

    public PaymentEvent(String type, String paymentId, String accountId, String summary) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.paymentId = paymentId;
        this.accountId = accountId;
        this.summary = summary;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public String getPaymentId() { return paymentId; }
    public String getAccountId() { return accountId; }
    public String getSummary() { return summary; }
    public Instant getCreatedAt() { return createdAt; }

    /**
     * Ordering key for this event: every event for one account shares the
     * account id as its key, so a consumer reading one key sees that account's
     * events in write order. That is the same contract a Kafka producer gets
     * from a keyed record (same key -> same partition -> order preserved).
     * No broker is involved here; the key exists so the log can be drained
     * into a real topic without changing the event shape.
     */
    public String partitionKey() { return accountId; }
}
