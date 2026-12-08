package com.dharma.healthdevice.service;

import com.dharma.healthdevice.model.TelemetryReading;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Ingestion pipeline: validate -> deduplicate by idempotency key -> publish
 * to the event bus -> consume and store. Processing is synchronous in this
 * demo service so a caller sees the result immediately; in production the
 * consumer runs on its own thread (or a Kafka consumer group) and the store
 * is a database, but the contract is identical: at-least-once delivery plus
 * idempotent processing, so a retry never double-counts a reading.
 */
@Service
public class TelemetryPipeline {

    public enum Outcome { STORED, DUPLICATE, REJECTED }

    public record IngestResult(Outcome outcome, String detail) {
    }

    private static final Set<String> KNOWN_METRICS = Set.of(
            "HEART_RATE", "TEMPERATURE", "SYSTOLIC_BP", "DIASTOLIC_BP", "OXYGEN_SATURATION");

    private static final Map<String, double[]> RANGES = Map.of(
            "HEART_RATE", new double[]{20, 250},
            "TEMPERATURE", new double[]{30, 45},
            "SYSTOLIC_BP", new double[]{50, 300},
            "DIASTOLIC_BP", new double[]{30, 200},
            "OXYGEN_SATURATION", new double[]{50, 100});

    private final EventBus eventBus;
    private final Map<String, List<TelemetryReading>> store = new ConcurrentHashMap<>();
    private final Set<String> seenKeys = ConcurrentHashMap.newKeySet();
    private final AtomicLong processed = new AtomicLong();
    private final AtomicLong duplicates = new AtomicLong();
    private final AtomicLong rejected = new AtomicLong();

    public TelemetryPipeline(@Value("${app.kafka.partitions:3}") int partitions) {
        this.eventBus = new EventBus(partitions);
    }

    /** Validate, dedupe and publish one reading. Returns STORED or DUPLICATE. */
    public IngestResult ingest(String deviceId, String metric, double value, String unit,
                               String idempotencyKey) {
        String problem = validate(metric, value, unit);
        if (problem != null) {
            rejected.incrementAndGet();
            return new IngestResult(Outcome.REJECTED, problem);
        }
        if (idempotencyKey != null && !idempotencyKey.isBlank()) {
            if (!seenKeys.add(deviceId + "|" + idempotencyKey)) {
                duplicates.incrementAndGet();
                return new IngestResult(Outcome.DUPLICATE, "idempotency key already seen");
            }
        }
        TelemetryReading reading = new TelemetryReading(deviceId, metric, value, unit,
                Instant.now(), idempotencyKey);
        // Payload is a simple pipe-delimited event; JSON encoding lives at the edge.
        String payload = String.join("|", deviceId, metric, Double.toString(value), unit,
                reading.timestamp().toString());
        eventBus.publish(deviceId, payload);
        // Synchronous consumer step: drain this group's unread records now.
        eventBus.consume("telemetry-processor", 100, record -> {
            String[] parts = record.payload().split("\\|", -1);
            if (parts.length != 5) {
                throw new IllegalArgumentException("malformed event payload: " + record.payload());
            }
            TelemetryReading stored = new TelemetryReading(parts[0], parts[1],
                    Double.parseDouble(parts[2]), parts[3], Instant.parse(parts[4]), null);
            store.computeIfAbsent(parts[0], k -> new CopyOnWriteArrayList<>()).add(stored);
            processed.incrementAndGet();
        });
        return new IngestResult(Outcome.STORED, "stored");
    }

    /** Batch ingest; each item is validated and deduped independently. */
    public List<IngestResult> ingestBatch(String deviceId,
                                          List<TelemetryReading> readings) {
        List<IngestResult> results = new ArrayList<>();
        for (TelemetryReading r : readings) {
            results.add(ingest(deviceId, r.metric(), r.value(), r.unit(), r.idempotencyKey()));
        }
        return results;
    }

    private String validate(String metric, double value, String unit) {
        if (metric == null || !KNOWN_METRICS.contains(metric)) {
            return "unknown metric: " + metric;
        }
        if (unit == null || unit.isBlank()) {
            return "unit is required";
        }
        if (!Double.isFinite(value)) {
            return "value must be a finite number";
        }
        double[] range = RANGES.get(metric);
        if (value < range[0] || value > range[1]) {
            return "value " + value + " outside plausible range for " + metric
                    + " [" + range[0] + ", " + range[1] + "]";
        }
        return null;
    }

    public List<TelemetryReading> readingsFor(String deviceId) {
        return List.copyOf(store.getOrDefault(deviceId, List.of()));
    }

    public EventBus eventBus() {
        return eventBus;
    }

    public Map<String, Long> metrics() {
        return Map.of(
                "processed", processed.get(),
                "duplicates", duplicates.get(),
                "rejected", rejected.get(),
                "deadLettered", (long) eventBus.deadLetters().size(),
                "consumerLag", eventBus.lag("telemetry-processor"),
                "eventsPublished", eventBus.totalRecords());
    }

    public List<EventBus.DeadLetter> deadLetters() {
        return Collections.unmodifiableList(eventBus.deadLetters());
    }
}
