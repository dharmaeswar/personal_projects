package com.dharma.banking.migration;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/**
 * A versioned domain event emitted when a legacy account is migrated.
 *
 * <p>Schema evolution: v1 carries legacyId, accountId and balance. v2 adds
 * {@code sourceSystem}. A consumer must read both versions — v1 events are
 * upgraded on read with sourceSystem defaulted to {@code LEGACY_CORE} — and
 * must reject any version it does not know instead of guessing. This is the
 * same contract a Kafka producer gets from a schema registry: same key, same
 * ordering, explicit version, unknown versions quarantined, never silently
 * dropped. No broker is involved here; the event shape is what a real topic
 * would carry.
 */
public class MigrationEvent {
    /** Current schema version emitted by the migration service. */
    public static final int CURRENT_SCHEMA_VERSION = 2;

    private final String id;
    private final String type = "ACCOUNT_MIGRATED";
    private final int schemaVersion;
    private final String legacyId;
    /** New account id; also the ordering key (see partitionKey). */
    private final String accountId;
    private final BigDecimal balance;
    /** Null in v1 events; always set in v2. */
    private final String sourceSystem;
    private final Instant createdAt;

    public MigrationEvent(int schemaVersion, String legacyId, String accountId,
            BigDecimal balance, String sourceSystem) {
        // Versions above CURRENT_SCHEMA_VERSION are constructible on purpose:
        // a consumer receives events from producers it does not control, and
        // must be able to hold an unknown-version event long enough to send
        // it to the dead-letter queue instead of guessing at it.
        if (schemaVersion < 1) {
            throw new IllegalArgumentException("schema version must be at least 1, got "
                    + schemaVersion);
        }
        this.id = UUID.randomUUID().toString();
        this.schemaVersion = schemaVersion;
        this.legacyId = legacyId;
        this.accountId = accountId;
        this.balance = balance;
        this.sourceSystem = sourceSystem;
        this.createdAt = Instant.now();
    }

    /** A v1 event as written by the first version of the migration job. */
    public static MigrationEvent v1(String legacyId, String accountId, BigDecimal balance) {
        return new MigrationEvent(1, legacyId, accountId, balance, null);
    }

    /** A v2 event as written by the current migration job. */
    public static MigrationEvent v2(String legacyId, String accountId, BigDecimal balance,
            String sourceSystem) {
        return new MigrationEvent(2, legacyId, accountId, balance, sourceSystem);
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public int getSchemaVersion() { return schemaVersion; }
    public String getLegacyId() { return legacyId; }
    public String getAccountId() { return accountId; }
    public BigDecimal getBalance() { return balance; }
    public String getSourceSystem() { return sourceSystem; }
    public Instant getCreatedAt() { return createdAt; }

    /** Source system, defaulting v1 events to the legacy core. */
    public String effectiveSourceSystem() {
        return sourceSystem == null ? "LEGACY_CORE" : sourceSystem;
    }

    /**
     * Ordering key: every event for one account shares the account id, so a
     * consumer reading one key sees that account's events in write order —
     * the same contract a keyed Kafka record gives (same key, same partition).
     */
    public String partitionKey() { return accountId; }
}
