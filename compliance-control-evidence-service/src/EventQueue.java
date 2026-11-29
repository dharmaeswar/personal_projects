package cces;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * In-memory model of a Kafka topic: events are published to a partition
 * keyed by account, each partition keeps its own offset, and consumers
 * drain in publish order. This is a local stand-in for a real broker —
 * it models partitioning and offsets, it is not a message broker.
 */
public final class EventQueue {
    public static final int PARTITIONS = 3;

    private final Map<Integer, List<TradeEvent>> partitions = new LinkedHashMap<>();
    private final Map<Integer, Long> offsets = new LinkedHashMap<>();
    private final List<TradeEvent> published = new ArrayList<>();

    public EventQueue() {
        for (int i = 0; i < PARTITIONS; i++) {
            partitions.put(i, new ArrayList<>());
            offsets.put(i, 0L);
        }
    }

    public static int partitionFor(String account) {
        return Math.floorMod(account.hashCode(), PARTITIONS);
    }

    /** Publish one event; returns its offset within its partition. */
    public long publish(TradeEvent event) {
        int p = partitionFor(event.account);
        List<TradeEvent> part = partitions.get(p);
        long offset = part.size();
        part.add(event);
        offsets.put(p, (long) part.size());
        published.add(event);
        return offset;
    }

    /** Drain in global publish order (per-partition order is preserved). */
    public List<TradeEvent> drainAll() {
        return new ArrayList<>(published);
    }

    public long offsetFor(int partition) {
        return offsets.get(partition);
    }

    public int size() {
        return published.size();
    }
}
