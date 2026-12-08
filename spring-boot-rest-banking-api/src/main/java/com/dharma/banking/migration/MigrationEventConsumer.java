package com.dharma.banking.migration;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * A consumer-group reader for migration events, modeled on Kafka consumer
 * semantics: one offset per partition key (account id), in-order processing
 * per key, idempotent redelivery, and a dead-letter queue.
 *
 * <p>Schema evolution: v1 events are upgraded on read (sourceSystem defaults
 * to LEGACY_CORE). An event whose schema version is unknown is never guessed
 * at — it goes to the dead-letter queue with the reason named. A redelivered
 * event (same event id) is skipped, not processed twice. No broker is
 * involved here; the offset, DLQ and upgrade rules are the contract a real
 * Kafka consumer group would run.
 */
public class MigrationEventConsumer {
    /** One event that could not be processed, kept for investigation. */
    public static class DeadLetter {
        private final String eventId;
        private final String reason;

        public DeadLetter(String eventId, String reason) {
            this.eventId = eventId;
            this.reason = reason;
        }

        public String getEventId() { return eventId; }
        public String getReason() { return reason; }
    }

    private final Map<String, Long> offsets = new HashMap<>();
    private final Set<String> seenEventIds = new HashSet<>();
    private final List<MigrationEvent> processed = new ArrayList<>();
    private final List<DeadLetter> deadLetter = new ArrayList<>();

    /**
     * Consumes a batch of events. Returns how many were processed; unknown
     * schema versions land in the dead-letter queue and duplicates are skipped.
     */
    public int consume(List<MigrationEvent> events) {
        int processedCount = 0;
        for (MigrationEvent event : events) {
            if (seenEventIds.contains(event.getId())) {
                continue;
            }
            if (event.getSchemaVersion() < 1
                    || event.getSchemaVersion() > MigrationEvent.CURRENT_SCHEMA_VERSION) {
                deadLetter.add(new DeadLetter(event.getId(),
                        "unknown schema version " + event.getSchemaVersion()));
                seenEventIds.add(event.getId());
                continue;
            }
            // v1 events read through the same path: sourceSystem defaults on read.
            event.effectiveSourceSystem();
            seenEventIds.add(event.getId());
            processed.add(event);
            offsets.merge(event.partitionKey(), 1L, Long::sum);
            processedCount++;
        }
        return processedCount;
    }

    /** Committed offset (events processed) for one partition key, or 0. */
    public long offsetFor(String partitionKey) {
        return offsets.getOrDefault(partitionKey, 0L);
    }

    public List<MigrationEvent> processed() {
        return Collections.unmodifiableList(new ArrayList<>(processed));
    }

    public List<DeadLetter> deadLetter() {
        return Collections.unmodifiableList(new ArrayList<>(deadLetter));
    }
}
