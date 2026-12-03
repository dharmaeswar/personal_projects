package com.dharma.voiceintel.service;

import com.dharma.voiceintel.aiaas.AiaasClient;
import com.dharma.voiceintel.aiaas.AiaasUnavailableException;
import com.dharma.voiceintel.aiaas.AnalysisResult;
import com.dharma.voiceintel.aiaas.SimulatedAiaasClient;
import com.dharma.voiceintel.aiaas.TranscriptionResult;
import com.dharma.voiceintel.dto.CreateCallRequest;
import com.dharma.voiceintel.model.CallRecord;
import com.dharma.voiceintel.model.CallStatus;
import com.dharma.voiceintel.model.Intelligence;
import com.dharma.voiceintel.model.QualityMetrics;
import com.dharma.voiceintel.repository.CallRepository;
import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

/**
 * The service behind the API: ingest calls (with idempotency), run the async
 * transcribe-then-analyze pipeline, and serve calls and their intelligence.
 *
 * <p>Pipeline: RECEIVED -> TRANSCRIBING (ASR via the AI service) -> ANALYZING
 * (sentiment/topics/summary) -> READY. Any AI-service failure after retries marks the
 * call FAILED with a reason, so a bad provider never leaves a call stuck mid-pipeline.
 */
@Service
public class CallProcessingService {

    private static final Set<Integer> ALLOWED_SAMPLE_RATES = Set.of(8000, 16000, 48000);

    private final CallRepository repository;
    private final AiaasClient aiaasClient;
    private final SimulatedAiaasClient simulatedClient;
    private final CallMetrics metrics;

    public CallProcessingService(CallRepository repository, AiaasClient aiaasClient,
                                 SimulatedAiaasClient simulatedClient) {
        this.repository = repository;
        this.aiaasClient = aiaasClient;
        this.simulatedClient = simulatedClient;
        this.metrics = new CallMetrics();
    }

    /** Returns the call a previous request with this key created, if any. */
    public Optional<CallRecord> findByIdempotencyKey(String key) {
        return repository.findCallIdByIdempotencyKey(key).flatMap(repository::findById);
    }

    /** Ingest one call. A repeated {@code idempotencyKey} returns the original call. */
    public CallRecord createCall(CreateCallRequest request, String idempotencyKey) {
        if (!ALLOWED_SAMPLE_RATES.contains(request.sampleRateHz())) {
            throw new IllegalArgumentException("sampleRateHz must be 8000, 16000 or 48000");
        }
        if (idempotencyKey != null && !idempotencyKey.isBlank()) {
            Optional<String> existing = repository.findCallIdByIdempotencyKey(idempotencyKey);
            if (existing.isPresent()) {
                metrics.replay();
                return repository.findById(existing.get()).orElseThrow();
            }
        }
        String id = "CA" + UUID.randomUUID().toString().replace("-", "");
        CallRecord call = new CallRecord(id, request.from(), request.to(),
                request.durationSeconds(), request.language(), request.audioCodec(),
                request.sampleRateHz(), request.referenceTranscript());
        repository.save(call);
        if (idempotencyKey != null && !idempotencyKey.isBlank()) {
            repository.saveIdempotencyKey(idempotencyKey, id);
        }
        metrics.created();
        return call;
    }

    public CallRecord getCall(String id) {
        return repository.findById(id).orElseThrow(() -> new CallNotFoundException(id));
    }

    /** Calls newest first, optionally filtered by status, paged. */
    public List<CallRecord> listCalls(Optional<CallStatus> status, int page, int size) {
        List<CallRecord> all = repository.findAll().stream()
                .filter(c -> status.isEmpty() || c.getStatus() == status.get())
                .sorted(Comparator.comparing(CallRecord::getCreatedAt).reversed())
                .toList();
        int from = Math.min(page * size, all.size());
        int to = Math.min(from + size, all.size());
        return all.subList(from, to);
    }

    public long countCalls(Optional<CallStatus> status) {
        return repository.findAll().stream()
                .filter(c -> status.isEmpty() || c.getStatus() == status.get())
                .count();
    }

    /** Queue async processing; the caller polls GET /v1/calls/{id} for READY. */
    @Async
    public CompletableFuture<Void> analyzeAsync(String id) {
        processCall(id);
        return CompletableFuture.completedFuture(null);
    }

    /** Run the whole pipeline synchronously. Used by tests and by the demo runner. */
    public CallRecord processCall(String id) {
        CallRecord call = getCall(id);
        if (call.getStatus() == CallStatus.READY) {
            return call;
        }
        try {
            call.setStatus(CallStatus.TRANSCRIBING);
            TranscriptionResult transcription = aiaasClient.transcribe(call);
            call.setStatus(CallStatus.ANALYZING);
            AnalysisResult analysis = aiaasClient.analyze(transcription.transcript());
            QualityMetrics quality = new QualityMetrics(
                    transcription.wordErrorRate(), transcription.latencyToFirstByteMs(),
                    simulatedClient.voiceNaturalness(call.getAudioCodec(), call.getSampleRateHz()),
                    transcription.referenceWords(), transcription.errorWords());
            call.setIntelligence(new Intelligence(transcription.transcript(),
                    analysis.sentimentScore(), analysis.sentimentLabel(), analysis.summary(),
                    analysis.topics(), quality));
            call.setStatus(CallStatus.READY);
            call.setProcessedAt(Instant.now());
            metrics.processed();
        } catch (AiaasUnavailableException ex) {
            call.setStatus(CallStatus.FAILED);
            call.setFailureReason("AI service unavailable after retries: " + ex.getMessage());
            call.setProcessedAt(Instant.now());
            metrics.failed();
        }
        repository.save(call);
        return call;
    }

    public CallMetrics getMetrics() {
        return metrics;
    }
}
