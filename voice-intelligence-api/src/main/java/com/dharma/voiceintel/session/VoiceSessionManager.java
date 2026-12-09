package com.dharma.voiceintel.session;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Owns live voice sessions end to end: connect, sequenced segments, heartbeat,
 * reconnection with replay of unacknowledged segments, checkpointed crash
 * recovery, graceful degradation when the speech model is down, and region
 * failover. Everything here is deterministic demo logic — no real audio, no
 * real network — but the state machine is the one a production voice service
 * runs: a reconnect must never lose an unacked segment and must never replay
 * an acked one.
 */
public class VoiceSessionManager {

    /** Missed heartbeats beyond this many reconnect attempts fail the session. */
    public static final int MAX_RECONNECT_ATTEMPTS = 3;

    private final Map<String, VoiceSession> sessions = new ConcurrentHashMap<>();

    /** Start a session for a call; it becomes ACTIVE once the client connects. */
    public VoiceSession startSession(String callId, String homeRegion, String failoverRegion) {
        if (callId == null || callId.isBlank()) {
            throw new IllegalArgumentException("callId is required");
        }
        if (homeRegion == null || homeRegion.isBlank()
                || failoverRegion == null || failoverRegion.isBlank()) {
            throw new IllegalArgumentException("homeRegion and failoverRegion are required");
        }
        if (homeRegion.equals(failoverRegion)) {
            throw new IllegalArgumentException("failoverRegion must differ from homeRegion");
        }
        VoiceSession session = new VoiceSession(callId, homeRegion, failoverRegion);
        sessions.put(session.getId(), session);
        return session;
    }

    /** Complete the handshake: CONNECTING -> ACTIVE. */
    public VoiceSession connect(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "connect");
        if (session.getState() != SessionState.CONNECTING) {
            throw new IllegalStateException("only a CONNECTING session can connect");
        }
        session.setState(SessionState.ACTIVE);
        session.setLastHeartbeatAt(Instant.now());
        return session;
    }

    /** Append one sequenced segment; returns its sequence number. */
    public long appendSegment(String sessionId, String payload) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "append a segment to");
        if (session.getState() != SessionState.ACTIVE
                && session.getState() != SessionState.DEGRADED) {
            throw new IllegalStateException(
                    "segments are accepted only while ACTIVE or DEGRADED");
        }
        if (payload == null || payload.isBlank()) {
            throw new IllegalArgumentException("segment payload is required");
        }
        long sequence = session.getNextSequence();
        session.addSegment(new VoiceSession.Segment(sequence, payload, false));
        session.setNextSequence(sequence + 1);
        return sequence;
    }

    /** Mark every segment up to {@code sequence} acknowledged by the client. */
    public void acknowledge(String sessionId, long sequence) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "acknowledge");
        if (sequence < 0 || sequence >= session.getNextSequence()) {
            throw new IllegalArgumentException("unknown sequence: " + sequence);
        }
        if (sequence <= session.getLastAcknowledgedSequence()) {
            return;
        }
        for (int i = 0; i < session.getSegments().size(); i++) {
            VoiceSession.Segment segment = session.getSegments().get(i);
            if (segment.sequence() <= sequence && !segment.acknowledged()) {
                session.replaceSegment(i, segment.withAcknowledged(true));
            }
        }
        session.setLastAcknowledgedSequence(sequence);
    }

    /** Record a client heartbeat; a stale session is flagged by {@link #checkHeartbeat}. */
    public void heartbeat(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "heartbeat");
        session.setLastHeartbeatAt(Instant.now());
    }

    /**
     * Flag a session whose heartbeat is older than {@code timeout}: ACTIVE ->
     * RECONNECTING. Callers then run {@link #reconnect} to resume it.
     */
    public VoiceSession checkHeartbeat(String sessionId, Duration timeout) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "check the heartbeat of");
        if (session.getState() == SessionState.ACTIVE
                && Duration.between(session.getLastHeartbeatAt(), Instant.now())
                        .compareTo(timeout) > 0) {
            session.setState(SessionState.RECONNECTING);
            session.setReconnectAttempts(session.getReconnectAttempts() + 1);
        }
        return session;
    }

    /**
     * Resume a RECONNECTING session and return the segments the client must
     * replay: exactly the unacknowledged ones, in order. After too many failed
     * reconnects the session FAILS instead of resuming.
     */
    public List<VoiceSession.Segment> reconnect(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "reconnect");
        if (session.getState() != SessionState.RECONNECTING) {
            throw new IllegalStateException("only a RECONNECTING session can reconnect");
        }
        if (session.getReconnectAttempts() > MAX_RECONNECT_ATTEMPTS) {
            session.setState(SessionState.FAILED);
            throw new IllegalStateException("session failed after too many reconnect attempts");
        }
        List<VoiceSession.Segment> replay = unacknowledged(session);
        session.setState(SessionState.ACTIVE);
        session.setLastHeartbeatAt(Instant.now());
        return replay;
    }

    /** Persist the acknowledged position so a crash restarts from here, not from zero. */
    public long checkpoint(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "checkpoint");
        session.setLastCheckpointSequence(session.getLastAcknowledgedSequence());
        return session.getLastCheckpointSequence();
    }

    /**
     * Recover after a crash: RECOVERING, then replay every segment after the
     * last checkpoint (acked ones are safe to resend — the client dedupes by
     * sequence — and unacked ones must not be lost), then ACTIVE.
     */
    public List<VoiceSession.Segment> crashRecover(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "recover");
        if (session.getState() != SessionState.ACTIVE
                && session.getState() != SessionState.RECONNECTING
                && session.getState() != SessionState.DEGRADED) {
            throw new IllegalStateException("only a live session can be crash-recovered");
        }
        session.setState(SessionState.RECOVERING);
        List<VoiceSession.Segment> replay = new ArrayList<>();
        for (VoiceSession.Segment segment : session.getSegments()) {
            if (segment.sequence() > session.getLastCheckpointSequence()) {
                replay.add(segment);
            }
        }
        session.setState(SessionState.ACTIVE);
        session.setLastHeartbeatAt(Instant.now());
        return replay;
    }

    /**
     * Graceful degradation: the speech model is down, so the session stays up
     * in TEXT_ONLY mode (dictation and transcript continue; voice features
     * pause) instead of dropping the call.
     */
    public VoiceSession degrade(String sessionId, String reason) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "degrade");
        if (reason == null || reason.isBlank()) {
            throw new IllegalArgumentException("a degradation reason is required");
        }
        session.setDegradationMode(VoiceSession.DegradationMode.TEXT_ONLY);
        session.setDegradationReason(reason);
        session.setState(SessionState.DEGRADED);
        return session;
    }

    /** Restore full voice after a degradation. */
    public VoiceSession restore(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "restore");
        if (session.getState() != SessionState.DEGRADED) {
            throw new IllegalStateException("only a DEGRADED session can be restored");
        }
        session.setDegradationMode(VoiceSession.DegradationMode.FULL);
        session.setDegradationReason(null);
        session.setState(SessionState.ACTIVE);
        return session;
    }

    /**
     * Multi-region failover: move the session to its failover region and mark
     * it RECONNECTING so the client resumes there with the unacked replay.
     */
    public VoiceSession failover(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "fail over");
        if (session.getActiveRegion().equals(session.getFailoverRegion())) {
            throw new IllegalStateException("session is already on its failover region");
        }
        session.setActiveRegion(session.getFailoverRegion());
        session.setState(SessionState.RECONNECTING);
        session.setReconnectAttempts(session.getReconnectAttempts() + 1);
        return session;
    }

    /** End a session normally. */
    public VoiceSession close(String sessionId) {
        VoiceSession session = require(sessionId);
        requireOpen(session, "close");
        session.setState(SessionState.CLOSED);
        return session;
    }

    public VoiceSession getSession(String sessionId) {
        return require(sessionId);
    }

    private List<VoiceSession.Segment> unacknowledged(VoiceSession session) {
        List<VoiceSession.Segment> replay = new ArrayList<>();
        for (VoiceSession.Segment segment : session.getSegments()) {
            if (!segment.acknowledged()) {
                replay.add(segment);
            }
        }
        return replay;
    }

    private VoiceSession require(String sessionId) {
        VoiceSession session = sessions.get(sessionId);
        if (session == null) {
            throw new NoSuchElementException("unknown session: " + sessionId);
        }
        return session;
    }

    private void requireOpen(VoiceSession session, String action) {
        if (session.getState() == SessionState.CLOSED
                || session.getState() == SessionState.FAILED) {
            throw new IllegalStateException(
                    "cannot " + action + " a " + session.getState() + " session");
        }
    }
}
