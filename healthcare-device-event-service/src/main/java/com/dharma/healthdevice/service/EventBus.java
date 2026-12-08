package com.dharma.healthdevice.service;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;

/**
 * In-process stand-in for a Kafka topic: partitioned, append-only log with
 * consumer-group offsets and a dead-letter queue. In production this maps to
 * a real Kafka / Amazon MSK topic (see README): same partition key, same
 * at-least-once + idempotent-consumer contract, no code change to publishers.
 *
 * <p>Partitioning: partition = floorMod(key.hashCode(), partitions), so all
 * events for one device land on one partition and stay ordered per device.
 */
public class EventBus {

    public record EventRecord(long offset, String key, String payload) {
    }

    public record DeadLetter(EventRecord record, String reason) {
    }

    private final int partitions;
    private final List<List<EventRecord>> log;
    private final Map<String, long[]> offsets = new ConcurrentHashMap<>();
    private final List<DeadLetter> deadLetters = new CopyOnWriteArrayList<>();
    private final AtomicLong sequence = new AtomicLong(0);

    public EventBus(int partitions) {
        if (partitions < 1) {
            throw new IllegalArgumentException("partitions must be >= 1");
        }
        this.partitions = partitions;
        this.log = new ArrayList<>(partitions);
        for (int i = 0; i < partitions; i++) {
            log.add(new CopyOnWriteArrayList<>());
        }
    }

    public int partitionFor(String key) {
        return Math.floorMod(key == null ? 0 : key.hashCode(), partitions);
    }

    /** Append a record; returns its offset within its partition. */
    public long publish(String key, String payload) {
        int partition = partitionFor(key);
        List<EventRecord> part = log.get(partition);
        EventRecord record = new EventRecord(sequence.getAndIncrement(), key, payload);
        part.add(record);
        return record.offset();
    }

    /**
     * Poll up to {@code maxRecords} unread records for a consumer group,
     * across partitions in partition order. Offsets advance only for records
     * handed out, so a crash before processing re-delivers them.
     */
    public List<EventRecord> poll(String groupId, int maxRecords) {
        long[] groupOffsets = offsets.computeIfAbsent(groupId, g -> new long[partitions]);
        List<EventRecord> out = new ArrayList<>();
        for (int p = 0; p < partitions && out.size() < maxRecords; p++) {
            List<EventRecord> part = log.get(p);
            long next = groupOffsets[p];
            for (int i = (int) next; i < part.size() && out.size() < maxRecords; i++) {
                out.add(part.get(i));
                groupOffsets[p] = i + 1;
            }
        }
        return out;
    }

    /**
     * Run {@code handler} over the group's unread records. A record the
     * handler rejects goes to the dead-letter queue with the reason instead
     * of blocking the partition.
     */
    public int consume(String groupId, int maxRecords, Consumer<EventRecord> handler) {
        List<EventRecord> batch = poll(groupId, maxRecords);
        for (EventRecord record : batch) {
            try {
                handler.accept(record);
            } catch (RuntimeException e) {
                deadLetters.add(new DeadLetter(record, e.getMessage()));
            }
        }
        return batch.size();
    }

    public List<DeadLetter> deadLetters() {
        return Collections.unmodifiableList(deadLetters);
    }

    public long lag(String groupId) {
        long[] groupOffsets = offsets.getOrDefault(groupId, new long[partitions]);
        long lag = 0;
        for (int p = 0; p < partitions; p++) {
            lag += log.get(p).size() - groupOffsets[p];
        }
        return lag;
    }

    public int partitions() {
        return partitions;
    }

    public long totalRecords() {
        return log.stream().mapToLong(List::size).sum();
    }
}
