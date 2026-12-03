package com.dharma.voiceintel.aiaas;

import com.dharma.voiceintel.model.CallRecord;
import java.time.Duration;
import java.time.Instant;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;

/**
 * Wraps an {@link AiaasClient} with the two resilience patterns the on-call rotation
 * depends on: retry with exponential backoff, and a circuit breaker.
 *
 * <ul>
 *   <li>Retry: up to 3 attempts per call; backoff doubles from {@code baseBackoffMs}
 *       (100 ms in production; tests pass 1 ms so the suite stays fast).</li>
 *   <li>Breaker: after 3 consecutive failed calls the breaker OPENS and later calls
 *       fail fast with {@link AiaasUnavailableException} instead of waiting on a dead
 *       provider. After {@code cooldown} one probe call is let through (half-open);
 *       it closes the breaker on success and re-opens it on failure.</li>
 * </ul>
 * Counters are exposed for the /v1/metrics endpoint so an on-call engineer can see
 * retries and breaker trips without digging through logs.
 */
public class ResilientAiaasClient implements AiaasClient {

    private final AiaasClient delegate;
    private final int maxAttempts;
    private final long baseBackoffMs;
    private final int failureThreshold;
    private final Duration cooldown;

    private final AtomicInteger consecutiveFailures = new AtomicInteger(0);
    private volatile Instant openedAt;
    private volatile boolean halfOpenProbeInFlight = false;
    private final AtomicLong retries = new AtomicLong(0);
    private final AtomicLong breakerTrips = new AtomicLong(0);

    public ResilientAiaasClient(AiaasClient delegate) {
        this(delegate, 3, 100, 3, Duration.ofSeconds(30));
    }

    public ResilientAiaasClient(AiaasClient delegate, int maxAttempts, long baseBackoffMs,
                                int failureThreshold, Duration cooldown) {
        this.delegate = delegate;
        this.maxAttempts = maxAttempts;
        this.baseBackoffMs = baseBackoffMs;
        this.failureThreshold = failureThreshold;
        this.cooldown = cooldown;
    }

    @Override
    public TranscriptionResult transcribe(CallRecord call) {
        return execute(() -> delegate.transcribe(call));
    }

    @Override
    public AnalysisResult analyze(String transcript) {
        return execute(() -> delegate.analyze(transcript));
    }

    private <T> T execute(Supplier<T> call) {
        checkBreaker();
        AiaasUnavailableException lastFailure = null;
        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                T result = call.get();
                recordSuccess();
                return result;
            } catch (AiaasUnavailableException ex) {
                lastFailure = ex;
                if (attempt < maxAttempts) {
                    retries.incrementAndGet();
                    sleep(baseBackoffMs * (1L << (attempt - 1)));
                }
            }
        }
        recordFailure();
        throw lastFailure;
    }

    private void checkBreaker() {
        Instant opened = openedAt;
        if (opened == null) return;
        if (Instant.now().isBefore(opened.plus(cooldown))) {
            throw new AiaasUnavailableException("AI service circuit breaker is OPEN");
        }
        synchronized (this) {
            if (openedAt != null && Instant.now().isAfter(openedAt.plus(cooldown))) {
                if (halfOpenProbeInFlight) {
                    throw new AiaasUnavailableException("AI service circuit breaker is OPEN");
                }
                halfOpenProbeInFlight = true; // half-open: this one call is the probe
            }
        }
    }

    private void recordSuccess() {
        consecutiveFailures.set(0);
        if (halfOpenProbeInFlight) {
            halfOpenProbeInFlight = false;
            openedAt = null; // probe passed: breaker CLOSED
        }
    }

    private void recordFailure() {
        if (halfOpenProbeInFlight) {
            halfOpenProbeInFlight = false;
            openedAt = Instant.now(); // probe failed: breaker OPEN again
            breakerTrips.incrementAndGet();
            return;
        }
        if (consecutiveFailures.incrementAndGet() >= failureThreshold) {
            openedAt = Instant.now();
            breakerTrips.incrementAndGet();
        }
    }

    private void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new AiaasUnavailableException("Interrupted while retrying AI service call");
        }
    }

    public boolean isBreakerOpen() {
        return openedAt != null && Instant.now().isBefore(openedAt.plus(cooldown));
    }

    public long getRetries() { return retries.get(); }
    public long getBreakerTrips() { return breakerTrips.get(); }
}
