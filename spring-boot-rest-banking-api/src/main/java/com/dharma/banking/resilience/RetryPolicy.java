package com.dharma.banking.resilience;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Supplier;

/**
 * Bounded retry with exponential backoff for transient downstream failures.
 * The sleeper is injected so tests record delays instead of really sleeping.
 * Non-transient failures should not be retried: callers pass a predicate
 * deciding which exceptions are worth another attempt.
 */
public class RetryPolicy {
    @FunctionalInterface
    public interface Sleeper { void sleep(Duration delay); }

    private final int maxAttempts;
    private final Duration baseDelay;
    private final Sleeper sleeper;

    public RetryPolicy(int maxAttempts, Duration baseDelay, Sleeper sleeper) {
        if (maxAttempts < 1) throw new IllegalArgumentException("maxAttempts must be >= 1");
        this.maxAttempts = maxAttempts;
        this.baseDelay = baseDelay;
        this.sleeper = sleeper;
    }

    public <T> T execute(Supplier<T> operation, java.util.function.Predicate<RuntimeException> retryable) {
        List<Duration> delays = new ArrayList<>();
        RuntimeException last = null;
        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                return operation.get();
            } catch (RuntimeException e) {
                last = e;
                if (attempt == maxAttempts || !retryable.test(e)) throw e;
                Duration delay = baseDelay.multipliedBy(1L << (attempt - 1));
                delays.add(delay);
                sleeper.sleep(delay);
            }
        }
        throw last; // unreachable: loop either returns or throws
    }
}
