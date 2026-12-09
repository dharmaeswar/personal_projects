package com.dharma.voiceintel.session;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/**
 * One live voice session. A session owns a sequenced stream of segments (audio
 * frames or transcript chunks) so a dropped connection can be resumed without
 * losing or duplicating work: the client replays only the segments the server
 * never acknowledged, and a crash restarts from the last checkpoint.
 *
 * <p>All state is in-memory demo state; a production service would persist the
 * checkpoint and the segment log (for example in Redis or DynamoDB) so a
 * different instance can take the session over after a crash.
 */
public class VoiceSession {

    /** One sequenced segment of a session: an audio frame or a transcript chunk. */
    public record Segment(long sequence, String payload, boolean acknowledged) {
        Segment withAcknowledged(boolean value) {
            return new Segment(sequence, payload, value);
        }
    }

    /** What the session still offers while degraded. */
    public enum DegradationMode {
        /** Full voice: live transcription plus speech features. */
        FULL,
        /** Speech model unavailable: keep the call up as text-only dictation. */
        TEXT_ONLY
    }

    private final String id;
    private final String callId;
    private final String homeRegion;
    private final String failoverRegion;
    private volatile String activeRegion;
    private volatile SessionState state;
    private volatile DegradationMode degradationMode;
    private volatile String degradationReason;
    private final List<Segment> segments = new ArrayList<>();
    private volatile long nextSequence = 1;
    private volatile long lastAcknowledgedSequence;
    private volatile long lastCheckpointSequence;
    private volatile int reconnectAttempts;
    private volatile Instant lastHeartbeatAt;
    private final Instant createdAt;

    public VoiceSession(String callId, String homeRegion, String failoverRegion) {
        this.id = "VS-" + UUID.randomUUID().toString().substring(0, 8);
        this.callId = callId;
        this.homeRegion = homeRegion;
        this.failoverRegion = failoverRegion;
        this.activeRegion = homeRegion;
        this.state = SessionState.CONNECTING;
        this.degradationMode = DegradationMode.FULL;
        this.lastAcknowledgedSequence = 0;
        this.lastCheckpointSequence = 0;
        this.reconnectAttempts = 0;
        this.lastHeartbeatAt = Instant.now();
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getCallId() { return callId; }
    public String getHomeRegion() { return homeRegion; }
    public String getFailoverRegion() { return failoverRegion; }
    public String getActiveRegion() { return activeRegion; }
    public void setActiveRegion(String region) { this.activeRegion = region; }
    public SessionState getState() { return state; }
    public void setState(SessionState state) { this.state = state; }
    public DegradationMode getDegradationMode() { return degradationMode; }
    public void setDegradationMode(DegradationMode mode) { this.degradationMode = mode; }
    public String getDegradationReason() { return degradationReason; }
    public void setDegradationReason(String reason) { this.degradationReason = reason; }
    public List<Segment> getSegments() { return List.copyOf(segments); }
    public void addSegment(Segment segment) { segments.add(segment); }
    public void replaceSegment(int index, Segment segment) { segments.set(index, segment); }
    public long getNextSequence() { return nextSequence; }
    public void setNextSequence(long nextSequence) { this.nextSequence = nextSequence; }
    public long getLastAcknowledgedSequence() { return lastAcknowledgedSequence; }
    public void setLastAcknowledgedSequence(long sequence) { this.lastAcknowledgedSequence = sequence; }
    public long getLastCheckpointSequence() { return lastCheckpointSequence; }
    public void setLastCheckpointSequence(long sequence) { this.lastCheckpointSequence = sequence; }
    public int getReconnectAttempts() { return reconnectAttempts; }
    public void setReconnectAttempts(int attempts) { this.reconnectAttempts = attempts; }
    public Instant getLastHeartbeatAt() { return lastHeartbeatAt; }
    public void setLastHeartbeatAt(Instant at) { this.lastHeartbeatAt = at; }
    public Instant getCreatedAt() { return createdAt; }
}
