package com.dharma.banking.resilience;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

class ResilienceTest {
    static class MutableClock extends Clock {
        private Instant now;
        MutableClock(Instant start) { this.now = start; }
        void advance(Duration d) { now = now.plus(d); }
        @Override public ZoneId getZone() { return ZoneOffset.UTC; }
        @Override public Clock withZone(ZoneId zone) { return this; }
        @Override public Instant instant() { return now; }
    }

    @Test
    void breakerOpensAfterThresholdAndFailsFast() {
        MutableClock clock = new MutableClock(Instant.parse("2026-12-10T00:00:00Z"));
        CircuitBreaker breaker = new CircuitBreaker(2, Duration.ofSeconds(30), clock);
        AtomicInteger calls = new AtomicInteger();
        SupplierFailing failing = new SupplierFailing(calls);
        assertThrows(IllegalStateException.class, () -> breaker.call(failing));
        assertEquals(CircuitBreaker.State.CLOSED, breaker.state());
        assertThrows(IllegalStateException.class, () -> breaker.call(failing));
        assertEquals(CircuitBreaker.State.OPEN, breaker.state());
        assertThrows(CircuitBreaker.CircuitOpenException.class, () -> breaker.call(failing));
        assertEquals(2, calls.get()); // third call never reached downstream
        assertEquals(1, breaker.rejectedCount());
    }

    @Test
    void halfOpenTrialClosesBreakerOnSuccess() {
        MutableClock clock = new MutableClock(Instant.parse("2026-12-10T00:00:00Z"));
        CircuitBreaker breaker = new CircuitBreaker(1, Duration.ofSeconds(30), clock);
        assertThrows(IllegalStateException.class,
                () -> breaker.call(() -> { throw new IllegalStateException("down"); }));
        clock.advance(Duration.ofSeconds(31));
        assertEquals(CircuitBreaker.State.HALF_OPEN, breaker.state());
        assertEquals("ok", breaker.call(() -> "ok"));
        assertEquals(CircuitBreaker.State.CLOSED, breaker.state());
        assertEquals(0, breaker.consecutiveFailures());
    }

    @Test
    void successResetsFailureCount() {
        MutableClock clock = new MutableClock(Instant.parse("2026-12-10T00:00:00Z"));
        CircuitBreaker breaker = new CircuitBreaker(3, Duration.ofSeconds(30), clock);
        assertThrows(IllegalStateException.class,
                () -> breaker.call(() -> { throw new IllegalStateException("down"); }));
        breaker.call(() -> "ok");
        assertEquals(0, breaker.consecutiveFailures());
    }

    @Test
    void retryBacksOffExponentiallyThenSucceeds() {
        List<Duration> slept = new ArrayList<>();
        RetryPolicy retry = new RetryPolicy(3, Duration.ofMillis(100), slept::add);
        AtomicInteger attempts = new AtomicInteger();
        String result = retry.execute(() -> {
            if (attempts.incrementAndGet() < 3) throw new IllegalStateException("transient");
            return "done";
        }, e -> true);
        assertEquals("done", result);
        assertEquals(List.of(Duration.ofMillis(100), Duration.ofMillis(200)), slept);
    }

    @Test
    void retryDoesNotRetryNonRetryableFailure() {
        List<Duration> slept = new ArrayList<>();
        RetryPolicy retry = new RetryPolicy(3, Duration.ofMillis(100), slept::add);
        AtomicInteger attempts = new AtomicInteger();
        assertThrows(IllegalArgumentException.class, () -> retry.execute(() -> {
            attempts.incrementAndGet();
            throw new IllegalArgumentException("bad input");
        }, e -> e instanceof IllegalStateException));
        assertEquals(1, attempts.get());
        assertEquals(List.of(), slept);
    }

    static class SupplierFailing implements java.util.function.Supplier<String> {
        private final AtomicInteger calls;
        SupplierFailing(AtomicInteger calls) { this.calls = calls; }
        @Override public String get() {
            calls.incrementAndGet();
            throw new IllegalStateException("downstream down");
        }
    }
}
