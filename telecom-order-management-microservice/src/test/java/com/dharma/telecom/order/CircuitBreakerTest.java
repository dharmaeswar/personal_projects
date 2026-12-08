package com.dharma.telecom.order;

import com.dharma.telecom.order.service.CircuitBreaker;
import org.junit.jupiter.api.Test;

import java.time.Duration;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class CircuitBreakerTest {

    @Test
    void opensAfterThresholdFailures() {
        CircuitBreaker breaker = new CircuitBreaker(3, Duration.ofSeconds(30));
        breaker.recordFailure();
        breaker.recordFailure();
        assertEquals(CircuitBreaker.State.CLOSED, breaker.getState());
        breaker.recordFailure();
        assertEquals(CircuitBreaker.State.OPEN, breaker.getState());
        assertFalse(breaker.allowCall());
    }

    @Test
    void successResetsFailureCount() {
        CircuitBreaker breaker = new CircuitBreaker(3, Duration.ofSeconds(30));
        breaker.recordFailure();
        breaker.recordFailure();
        breaker.recordSuccess();
        assertEquals(0, breaker.getConsecutiveFailures());
        breaker.recordFailure();
        breaker.recordFailure();
        assertEquals(CircuitBreaker.State.CLOSED, breaker.getState());
    }

    @Test
    void halfOpenAfterCooldownThenClosesOnSuccess() throws InterruptedException {
        CircuitBreaker breaker = new CircuitBreaker(2, Duration.ofMillis(50));
        breaker.recordFailure();
        breaker.recordFailure();
        assertEquals(CircuitBreaker.State.OPEN, breaker.getState());
        Thread.sleep(80);
        assertTrue(breaker.allowCall());
        assertEquals(CircuitBreaker.State.HALF_OPEN, breaker.getState());
        breaker.recordSuccess();
        assertEquals(CircuitBreaker.State.CLOSED, breaker.getState());
    }

    @Test
    void failureInHalfOpenReopens() throws InterruptedException {
        CircuitBreaker breaker = new CircuitBreaker(2, Duration.ofMillis(50));
        breaker.recordFailure();
        breaker.recordFailure();
        Thread.sleep(80);
        assertTrue(breaker.allowCall());
        breaker.recordFailure();
        assertEquals(CircuitBreaker.State.OPEN, breaker.getState());
    }
}
