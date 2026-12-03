package com.dharma.voiceintel.model;

import java.time.Instant;

/**
 * One ingested call. The record is mutable on purpose: the async pipeline moves it
 * RECEIVED -> TRANSCRIBING -> ANALYZING -> READY (or FAILED) and attaches the
 * intelligence once analysis finishes. All fields are set at creation except
 * {@code intelligence}, {@code failureReason}, and the timestamps the pipeline fills in.
 */
public class CallRecord {
    private final String id;
    private final String from;
    private final String to;
    private final int durationSeconds;
    private final String language;
    private final String audioCodec;
    private final int sampleRateHz;
    /** Scripted words the caller said; the demo audio stand-in the ASR is scored against. */
    private final String referenceTranscript;
    private final Instant createdAt;
    private volatile CallStatus status;
    private volatile Intelligence intelligence;
    private volatile String failureReason;
    private volatile Instant processedAt;

    public CallRecord(String id, String from, String to, int durationSeconds, String language,
                      String audioCodec, int sampleRateHz, String referenceTranscript) {
        this.id = id;
        this.from = from;
        this.to = to;
        this.durationSeconds = durationSeconds;
        this.language = language;
        this.audioCodec = audioCodec;
        this.sampleRateHz = sampleRateHz;
        this.referenceTranscript = referenceTranscript;
        this.createdAt = Instant.now();
        this.status = CallStatus.RECEIVED;
    }

    public String getId() { return id; }
    public String getFrom() { return from; }
    public String getTo() { return to; }
    public int getDurationSeconds() { return durationSeconds; }
    public String getLanguage() { return language; }
    public String getAudioCodec() { return audioCodec; }
    public int getSampleRateHz() { return sampleRateHz; }
    public String getReferenceTranscript() { return referenceTranscript; }
    public Instant getCreatedAt() { return createdAt; }
    public CallStatus getStatus() { return status; }
    public void setStatus(CallStatus status) { this.status = status; }
    public Intelligence getIntelligence() { return intelligence; }
    public void setIntelligence(Intelligence intelligence) { this.intelligence = intelligence; }
    public String getFailureReason() { return failureReason; }
    public void setFailureReason(String failureReason) { this.failureReason = failureReason; }
    public Instant getProcessedAt() { return processedAt; }
    public void setProcessedAt(Instant processedAt) { this.processedAt = processedAt; }
}
