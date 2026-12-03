package com.dharma.voiceintel.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.voiceintel.aiaas.AiaasClient;
import com.dharma.voiceintel.aiaas.AiaasUnavailableException;
import com.dharma.voiceintel.aiaas.AnalysisResult;
import com.dharma.voiceintel.aiaas.ResilientAiaasClient;
import com.dharma.voiceintel.aiaas.SimulatedAiaasClient;
import com.dharma.voiceintel.aiaas.TranscriptionResult;
import com.dharma.voiceintel.dto.CreateCallRequest;
import com.dharma.voiceintel.model.CallRecord;
import com.dharma.voiceintel.model.CallStatus;
import com.dharma.voiceintel.repository.InMemoryCallRepository;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class CallProcessingServiceTest {

    private CallProcessingService service;
    private InMemoryCallRepository repository;

    private static CreateCallRequest request(String transcript) {
        return new CreateCallRequest("+17165550100", "+17165550101", 120, "en-US",
                "OPUS", 48000, transcript);
    }

    private static CallProcessingService serviceWith(AiaasClient client) {
        return new CallProcessingService(new InMemoryCallRepository(),
                client, new SimulatedAiaasClient());
    }

    @BeforeEach
    void setUp() {
        repository = new InMemoryCallRepository();
        AiaasClient resilient = new ResilientAiaasClient(
                new SimulatedAiaasClient(), 3, 1, 3, Duration.ofMillis(50));
        service = new CallProcessingService(repository, resilient, new SimulatedAiaasClient());
    }

    @Test
    void createCallStartsInReceived() {
        CallRecord call = service.createCall(
                request("hello thank you for calling support"), null);
        assertEquals(CallStatus.RECEIVED, call.getStatus());
        assertTrue(call.getId().startsWith("CA"));
        assertEquals(1, service.getMetrics().getCallsCreated());
    }

    @Test
    void createCallRejectsUnsupportedSampleRate() {
        assertThrows(IllegalArgumentException.class, () -> service.createCall(
                new CreateCallRequest("+17165550100", "+17165550101", 60, "en-US",
                        "OPUS", 12000, "hello"), null));
    }

    @Test
    void idempotentReplayReturnsTheOriginalCall() {
        CallRecord first = service.createCall(
                request("hello thank you for calling support"), "key-1");
        CallRecord second = service.createCall(
                request("a different transcript for the same key"), "key-1");
        assertEquals(first.getId(), second.getId());
        assertEquals(1, service.getMetrics().getCallsCreated());
        assertEquals(1, service.getMetrics().getIdempotentReplays());
    }

    @Test
    void processCallProducesReadyWithIntelligence() {
        CallRecord call = service.createCall(
                request("thank you this was excellent great help wonderful service"), null);
        CallRecord done = service.processCall(call.getId());
        assertEquals(CallStatus.READY, done.getStatus());
        assertNotNull(done.getIntelligence());
        assertEquals("POSITIVE", done.getIntelligence().sentimentLabel());
        assertTrue(done.getIntelligence().topics().contains("COMPLIMENT"));
        assertTrue(done.getIntelligence().quality().wordErrorRate() <= 0.2);
        assertTrue(done.getIntelligence().quality().latencyToFirstByteMs() >= 90);
        assertEquals(1, service.getMetrics().getCallsProcessed());
    }

    @Test
    void processCallMarksFailedWhenProviderIsDown() {
        AiaasClient down = new AiaasClient() {
            @Override
            public TranscriptionResult transcribe(CallRecord call) {
                throw new AiaasUnavailableException("provider down");
            }

            @Override
            public AnalysisResult analyze(String transcript) {
                throw new AiaasUnavailableException("provider down");
            }
        };
        CallProcessingService failing = serviceWith(
                new ResilientAiaasClient(down, 3, 1, 3, Duration.ofMillis(50)));
        CallRecord call = failing.createCall(request("hello world test call"), null);
        CallRecord done = failing.processCall(call.getId());
        assertEquals(CallStatus.FAILED, done.getStatus());
        assertTrue(done.getFailureReason().contains("AI service unavailable"));
        assertEquals(1, failing.getMetrics().getCallsFailed());
    }

    @Test
    void getCallThrowsForUnknownId() {
        assertThrows(CallNotFoundException.class, () -> service.getCall("CA-no-such-call"));
    }

    @Test
    void processCallOnReadyCallIsANoop() {
        CallRecord call = service.createCall(request("hello world test call today"), null);
        service.processCall(call.getId());
        long processed = service.getMetrics().getCallsProcessed();
        service.processCall(call.getId());
        assertEquals(processed, service.getMetrics().getCallsProcessed());
    }

    @Test
    void listCallsFiltersByStatusAndPages() {
        CallRecord a = service.createCall(request("first call transcript here today"), null);
        service.createCall(request("second call transcript here today"), null);
        service.processCall(a.getId());
        List<CallRecord> ready = service.listCalls(Optional.of(CallStatus.READY), 0, 20);
        assertEquals(1, ready.size());
        assertEquals(a.getId(), ready.get(0).getId());
        assertEquals(1, service.countCalls(Optional.of(CallStatus.READY)));
        assertEquals(2, service.countCalls(Optional.empty()));
        assertTrue(service.listCalls(Optional.empty(), 5, 20).isEmpty());
    }
}
