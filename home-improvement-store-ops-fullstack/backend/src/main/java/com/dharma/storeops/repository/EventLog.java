package com.dharma.storeops.repository;

import com.dharma.storeops.model.DomainEvent;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;
import org.springframework.stereotype.Repository;

/**
 * Append-only in-memory event log. This is the seam where a Kafka producer
 * would publish: every entry here maps 1:1 to a message on a store-ops topic.
 */
@Repository
public class EventLog {
    private final List<DomainEvent> events = new CopyOnWriteArrayList<>();
    private final AtomicLong sequence = new AtomicLong(0);

    public DomainEvent append(String type, String entityId, String summary) {
        DomainEvent event = new DomainEvent(
                sequence.incrementAndGet(), type, entityId, summary, Instant.now());
        events.add(event);
        return event;
    }

    public List<DomainEvent> findAll() {
        return new ArrayList<>(events);
    }

    public List<DomainEvent> findByType(String type) {
        return events.stream().filter(e -> e.getType().equals(type)).toList();
    }
}
