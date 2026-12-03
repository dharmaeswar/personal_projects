package com.dharma.voiceintel.aiaas;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.voiceintel.model.CallRecord;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

/** Exercises retry and circuit-breaker behaviour with a stub provider that fails on demand. */
class ResilientAiaasClientTest {

    private static CallRecord call() {
        return new CallRecord("CAtest2", "+17165550100", "+17165550101", 60,
                "en-US", "PCMU", 8000, "hello world this is a test call");
    }

    /** Stub provider: fails the first {@code failuresBeforeSuccess} transcriptions, then works. */
    private static class FlakyClient implements AiaasClient {
        private final int failuresBeforeSuccess;
        private final AtomicInteger calls = new AtomicInteger(0);
        private final SimulatedAiaasClient real = new SimulatedAiaasClient();

        FlakyClient(int failuresBeforeSuccess) {
            this.failuresBeforeSuccess = failuresBeforeSuccess;
        }

        @Override
        public TranscriptionResult transcribe(CallRecord call) {
            if (calls.incrementAndGet() <= failuresBeforeSuccess) {
                throw new AiaasUnavailableException("provider 503");
            }
            return real.transcribe(call);
        }

        @Override
        public AnalysisResult analyze(String transcript) {
            return real.analyze(transcript);
        }

        int calls() { return calls.get(); }
    }

    private ResilientAiaasClient resilient(AiaasClient delegate) {
        return new ResilientAiaasClient(delegate, 3, 1, 3, Duration.ofMillis(200));
    }

    @Test
    void successOnFirstTryNeedsNoRetry() {
        FlakyClient flaky = new FlakyClient(0);
        ResilientAiaasClient client = resilient(flaky);
        client.transcribe(call());
        assertEquals(1, flaky.calls());
        assertEquals(0, client.getRetries());
    }

    @Test
    void transientFailuresAreRetriedThenSucceed() {
        FlakyClient flaky = new FlakyClient(2);
        ResilientAiaasClient client = resilient(flaky);
        TranscriptionResult result = client.transcribe(call());
        assertEquals(3, flaky.calls());
        assertEquals(2, client.getRetries());
        assertTrue(result.transcript().contains("hello"));
    }

    @Test
    void persistentFailureThrowsAfterThreeAttempts() {
        FlakyClient flaky = new FlakyClient(10);
        ResilientAiaasClient client = resilient(flaky);
        assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        assertEquals(3, flaky.calls());
    }

    @Test
    void breakerOpensAfterThreeConsecutiveFailedCalls() {
        FlakyClient flaky = new FlakyClient(100);
        ResilientAiaasClient client = resilient(flaky);
        for (int i = 0; i < 3; i++) {
            assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        }
        assertTrue(client.isBreakerOpen());
        assertEquals(1, client.getBreakerTrips());
    }

    @Test
    void openBreakerFailsFastWithoutCallingTheProvider() {
        FlakyClient flaky = new FlakyClient(100);
        ResilientAiaasClient client = resilient(flaky);
        for (int i = 0; i < 3; i++) {
            assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        }
        int callsAfterOpen = flaky.calls();
        assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        assertEquals(callsAfterOpen, flaky.calls(), "open breaker must not call the provider");
    }

    @Test
    void breakerClosesAfterCooldownWhenProbeSucceeds() throws InterruptedException {
        FlakyClient flaky = new FlakyClient(1); // fails the first call only, then recovers
        ResilientAiaasClient client = new ResilientAiaasClient(flaky, 1, 1, 1, Duration.ofMillis(50));
        assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        assertTrue(client.isBreakerOpen());
        Thread.sleep(80); // cooldown passes; next call is the half-open probe
        TranscriptionResult result = client.transcribe(call());
        assertFalse(client.isBreakerOpen());
        assertTrue(result.transcript().contains("hello"));
    }

    @Test
    void failedProbeReopensTheBreaker() throws InterruptedException {
        FlakyClient flaky = new FlakyClient(100);
        ResilientAiaasClient client = new ResilientAiaasClient(flaky, 1, 1, 1, Duration.ofMillis(50));
        assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        assertTrue(client.isBreakerOpen());
        Thread.sleep(80);
        assertThrows(AiaasUnavailableException.class, () -> client.transcribe(call()));
        assertTrue(client.isBreakerOpen());
        assertEquals(2, client.getBreakerTrips());
    }
}
