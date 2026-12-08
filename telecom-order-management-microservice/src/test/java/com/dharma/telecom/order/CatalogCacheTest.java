package com.dharma.telecom.order;

import com.dharma.telecom.order.service.CatalogCache;
import org.junit.jupiter.api.Test;

import java.time.Duration;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class CatalogCacheTest {

    @Test
    void firstLookupMissesThenHits() {
        CatalogCache cache = new CatalogCache();
        assertTrue(cache.getPlan("BIZ-UNLTD").isPresent());
        assertEquals(0, cache.getHits());
        assertEquals(1, cache.getMisses());
        assertTrue(cache.getPlan("BIZ-UNLTD").isPresent());
        assertEquals(1, cache.getHits());
        assertEquals(0.5, cache.hitRatio(), 0.001);
    }

    @Test
    void unknownPlanIsAlwaysAMiss() {
        CatalogCache cache = new CatalogCache();
        assertTrue(cache.getPlan("NOPE").isEmpty());
        assertTrue(cache.getPlan("NOPE").isEmpty());
        assertEquals(0, cache.getHits());
        assertEquals(2, cache.getMisses());
    }

    @Test
    void entryExpiresAfterTtl() throws InterruptedException {
        CatalogCache cache = new CatalogCache(Duration.ofMillis(50));
        cache.getPlan("BIZ-ESS");
        assertEquals(1, cache.getHits() + cache.getMisses());
        Thread.sleep(80);
        cache.getPlan("BIZ-ESS");
        assertEquals(0, cache.getHits());
        assertEquals(2, cache.getMisses());
    }

    @Test
    void evictForcesReload() {
        CatalogCache cache = new CatalogCache();
        cache.getPlan("BIZ-TABLET");
        cache.getPlan("BIZ-TABLET");
        assertEquals(1, cache.getHits());
        cache.evict("BIZ-TABLET");
        cache.getPlan("BIZ-TABLET");
        assertEquals(1, cache.getHits());
        assertEquals(2, cache.getMisses());
    }
}
