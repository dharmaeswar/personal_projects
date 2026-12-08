package com.dharma.banking.digitalassets;

import java.time.Instant;
import java.util.UUID;

/**
 * One entry in the digital-assets outbox: a domain event written in the same step
 * as the state change it describes, so a downstream consumer (reconciliation,
 * monitoring, audit) can never miss it. Append-only; never edited after writing.
 * The correlationId is the end-to-end key: every event for one movement shares
 * it, so an engineer can replay a single transaction across the bank application,
 * the custody provider and the wallet layers in write order.
 */
public class DigitalAssetEvent {
    private final String id;
    private final String type;
    private final String transferId;
    private final String correlationId;
    private final String summary;
    private final Instant createdAt;

    public DigitalAssetEvent(String type, String transferId, String correlationId, String summary) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.transferId = transferId;
        this.correlationId = correlationId;
        this.summary = summary;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public String getTransferId() { return transferId; }
    public String getCorrelationId() { return correlationId; }
    public String getSummary() { return summary; }
    public Instant getCreatedAt() { return createdAt; }

    /** Ordering key: every event for one movement shares its correlation id. */
    public String partitionKey() { return correlationId; }
}
