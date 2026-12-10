package com.dharma.banking.content;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import org.junit.jupiter.api.Test;

class ContentServiceTest {
    static class MutableClock extends Clock {
        private Instant now;
        MutableClock(Instant start) { this.now = start; }
        void advance(Duration d) { now = now.plus(d); }
        @Override public ZoneId getZone() { return ZoneOffset.UTC; }
        @Override public Clock withZone(ZoneId zone) { return this; }
        @Override public Instant instant() { return now; }
    }

    private ContentService service(MutableClock clock) {
        return new ContentService(Duration.ofMinutes(5), clock);
    }

    @Test
    void draftIsNotServedUntilPublished() {
        var svc = service(new MutableClock(Instant.parse("2026-12-10T00:00:00Z")));
        svc.saveDraft("offers", "Offers", "body");
        assertTrue(svc.getPublished("offers").isEmpty());
        svc.publish("offers");
        assertEquals("Offers", svc.getPublished("offers").orElseThrow().title());
    }

    @Test
    void versionIncrementsOnEachSave() {
        var svc = service(new MutableClock(Instant.parse("2026-12-10T00:00:00Z")));
        assertEquals(1, svc.saveDraft("offers", "A", "b").version());
        assertEquals(2, svc.saveDraft("offers", "A2", "b2").version());
    }

    @Test
    void invalidSlugAndBlankFieldsRejected() {
        var svc = service(new MutableClock(Instant.parse("2026-12-10T00:00:00Z")));
        assertThrows(IllegalArgumentException.class, () -> svc.saveDraft("Bad Slug!", "t", "b"));
        assertThrows(IllegalArgumentException.class, () -> svc.saveDraft("ok", " ", "b"));
        assertThrows(IllegalArgumentException.class, () -> svc.publish("missing"));
    }

    @Test
    void publishInvalidatesCacheSoReadersSeeNewVersion() {
        var clock = new MutableClock(Instant.parse("2026-12-10T00:00:00Z"));
        var svc = service(clock);
        svc.saveDraft("offers", "V1", "b1");
        svc.publish("offers");
        assertEquals("V1", svc.getPublished("offers").orElseThrow().title());
        assertEquals(1, svc.cacheSize());
        svc.saveDraft("offers", "V2", "b2");
        svc.publish("offers");
        assertEquals("V2", svc.getPublished("offers").orElseThrow().title());
    }

    @Test
    void cachedCopyExpiresAfterTtl() {
        var clock = new MutableClock(Instant.parse("2026-12-10T00:00:00Z"));
        var svc = service(clock);
        svc.saveDraft("offers", "V1", "b1");
        svc.publish("offers");
        svc.getPublished("offers");
        clock.advance(Duration.ofMinutes(6));
        // Still served (reloaded from store) and cache repopulated.
        assertEquals("V1", svc.getPublished("offers").orElseThrow().title());
        assertEquals(1, svc.cacheSize());
    }

    @Test
    void unknownSlugReturnsEmpty() {
        var svc = service(new MutableClock(Instant.parse("2026-12-10T00:00:00Z")));
        assertTrue(svc.getPublished("nope").isEmpty());
    }
}
