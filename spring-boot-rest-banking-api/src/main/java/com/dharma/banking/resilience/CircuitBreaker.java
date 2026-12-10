package com.dharma.banking.resilience;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.function.Supplier;

/**
 * Minimal circuit breaker for downstream banking calls (Frost Bank SWE II,
 * Digital Services, R262438): after {@code failureThreshold} consecutive
 * failures the breaker opens and calls fail fast for {@code openDuration};
 * then one half-open trial call decides whether it closes again.
 * Synthetic demo code; no real downstream system is called.
 */
public class CircuitBreaker {
    public enum State { CLOSED, OPEN, HALF_OPEN }

    public static class CircuitOpenException extends RuntimeException {
        public CircuitOpenException(String message) { super(message); }
    }

    private final int failureThreshold;
    private final Duration openDuration;
    private final Clock clock;
    private int consecutiveFailures;
    private Instant openedAt;
    private long rejectedCount;

    public CircuitBreaker(int failureThreshold, Duration openDuration, Clock clock) {
        if (failureThreshold < 1) throw new IllegalArgumentException("failureThreshold must be >= 1");
        this.failureThreshold = failureThreshold;
        this.openDuration = Objects.requireNonNull(openDuration);
        this.clock = Objects.requireNonNull(clock);
    }

    public synchronized State state() {
        if (openedAt == null) return State.CLOSED;
        return clock.instant().isBefore(openedAt.plus(openDuration)) ? State.OPEN : State.HALF_OPEN;
    }

    public synchronized long rejectedCount() { return rejectedCount; }
    public synchronized int consecutiveFailures() { return consecutiveFailures; }

    public <T> T call(Supplier<T> downstream) {
        synchronized (this) {
            if (state() == State.OPEN) {
                rejectedCount++;
                throw new CircuitOpenException("circuit open; failing fast without calling downstream");
            }
        }
        try {
            T result = downstream.get();
            synchronized (this) { consecutiveFailures = 0; openedAt = null; }
            return result;
        } catch (RuntimeException e) {
            synchronized (this) {
                consecutiveFailures++;
                if (consecutiveFailures >= failureThreshold) openedAt = clock.instant();
            }
            throw e;
        }
    }
}
