package com.dharma.telecom.order.service;

import com.dharma.telecom.order.model.Plan;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

/**
 * TTL cache for the plan catalog, shaped like the Redis cache the JD names:
 * get/set with a TTL, hit/miss counters, lazy expiry on read. The backing store
 * here is in-memory; swapping it for a Redis client keeps the same interface,
 * and no Redis deployment is claimed.
 */
@Component
public class CatalogCache {

    private static final List<Plan> CATALOG = List.of(
            new Plan("BIZ-UNLTD", "Business Unlimited", new BigDecimal("45.00"), true),
            new Plan("BIZ-ESS", "Business Essential", new BigDecimal("30.00"), true),
            new Plan("BIZ-TABLET", "Business Tablet", new BigDecimal("20.00"), true),
            new Plan("BIZ-RETIRED", "Legacy Business Plan", new BigDecimal("25.00"), false)
    );

    private record Entry(Plan plan, Instant expiresAt) {
    }

    private final Map<String, Entry> store = new ConcurrentHashMap<>();
    private final Duration ttl;
    private final AtomicLong hits = new AtomicLong();
    private final AtomicLong misses = new AtomicLong();

    public CatalogCache() {
        this(Duration.ofMinutes(10));
    }

    public CatalogCache(Duration ttl) {
        this.ttl = ttl;
    }

    /** Look a plan up through the cache; a miss loads it from the catalog. */
    public Optional<Plan> getPlan(String planCode) {
        Entry entry = store.get(planCode);
        if (entry != null && Instant.now().isBefore(entry.expiresAt())) {
            hits.incrementAndGet();
            return Optional.of(entry.plan());
        }
        misses.incrementAndGet();
        return CATALOG.stream()
                .filter(p -> p.getPlanCode().equals(planCode))
                .findFirst()
                .map(plan -> {
                    store.put(planCode, new Entry(plan, Instant.now().plus(ttl)));
                    return plan;
                });
    }

    public void evict(String planCode) {
        store.remove(planCode);
    }

    public long getHits() {
        return hits.get();
    }

    public long getMisses() {
        return misses.get();
    }

    public double hitRatio() {
        long total = hits.get() + misses.get();
        return total == 0 ? 0.0 : (double) hits.get() / total;
    }
}
