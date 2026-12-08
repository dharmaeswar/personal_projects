package com.dharma.telecom.order.service;

import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.Instant;

/**
 * Circuit breaker around the downstream provisioning call: CLOSED normally,
 * OPEN after {@code failureThreshold} consecutive failures (calls fail fast
 * instead of hitting a sick downstream), HALF_OPEN after the cooldown, where
 * one probe decides whether to close again. Thread-safe by synchronized guard.
 */
@Component
public class CircuitBreaker {

    public enum State {
        CLOSED, OPEN, HALF_OPEN
    }

    private final int failureThreshold;
    private final Duration openDuration;
    private State state = State.CLOSED;
    private int consecutiveFailures = 0;
    private Instant openedAt;

    public CircuitBreaker() {
        this(3, Duration.ofSeconds(30));
    }

    public CircuitBreaker(int failureThreshold, Duration openDuration) {
        this.failureThreshold = failureThreshold;
        this.openDuration = openDuration;
    }

    public synchronized boolean allowCall() {
        if (state == State.OPEN) {
            if (Instant.now().isAfter(openedAt.plus(openDuration))) {
                state = State.HALF_OPEN;
                return true;
            }
            return false;
        }
        return true;
    }

    public synchronized void recordSuccess() {
        consecutiveFailures = 0;
        state = State.CLOSED;
    }

    public synchronized void recordFailure() {
        consecutiveFailures++;
        if (state == State.HALF_OPEN || consecutiveFailures >= failureThreshold) {
            state = State.OPEN;
            openedAt = Instant.now();
        }
    }

    public synchronized State getState() {
        if (state == State.OPEN && Instant.now().isAfter(openedAt.plus(openDuration))) {
            state = State.HALF_OPEN;
        }
        return state;
    }

    public synchronized int getConsecutiveFailures() {
        return consecutiveFailures;
    }
}
