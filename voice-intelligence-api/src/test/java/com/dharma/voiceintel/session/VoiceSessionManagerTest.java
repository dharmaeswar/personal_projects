package com.dharma.voiceintel.session;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class VoiceSessionManagerTest {

    private VoiceSessionManager manager;
    private VoiceSession session;

    @BeforeEach
    void setUp() {
        manager = new VoiceSessionManager();
        session = manager.startSession("CA-12345678", "us-west-2", "us-east-1");
    }

    private VoiceSession activeSession() {
        manager.connect(session.getId());
        return manager.getSession(session.getId());
    }

    private void appendThree() {
        manager.appendSegment(session.getId(), "hello");
        manager.appendSegment(session.getId(), "this is a test");
        manager.appendSegment(session.getId(), "goodbye");
    }

    @Test
    void startSessionBeginsConnectingOnHomeRegion() {
        assertEquals(SessionState.CONNECTING, session.getState());
        assertEquals("us-west-2", session.getActiveRegion());
        assertEquals(VoiceSession.DegradationMode.FULL, session.getDegradationMode());
        assertTrue(session.getId().startsWith("VS-"));
    }

    @Test
    void startSessionRejectsSameFailoverRegion() {
        assertThrows(IllegalArgumentException.class,
                () -> manager.startSession("CA-1", "us-west-2", "us-west-2"));
    }

    @Test
    void connectMovesSessionToActive() {
        assertEquals(SessionState.ACTIVE, manager.connect(session.getId()).getState());
    }

    @Test
    void connectTwiceIsRejected() {
        manager.connect(session.getId());
        assertThrows(IllegalStateException.class, () -> manager.connect(session.getId()));
    }

    @Test
    void segmentsAreSequencedFromOne() {
        activeSession();
        assertEquals(1, manager.appendSegment(session.getId(), "hello"));
        assertEquals(2, manager.appendSegment(session.getId(), "world"));
        assertEquals(2, manager.getSession(session.getId()).getSegments().size());
    }

    @Test
    void acknowledgeAdvancesOnlyUpToTheAckedSequence() {
        activeSession();
        appendThree();
        manager.acknowledge(session.getId(), 2);
        assertEquals(2, manager.getSession(session.getId()).getLastAcknowledgedSequence());
        assertTrue(manager.getSession(session.getId()).getSegments().get(0).acknowledged());
        assertTrue(manager.getSession(session.getId()).getSegments().get(1).acknowledged());
    }

    @Test
    void reconnectReplaysOnlyUnacknowledgedSegments() {
        activeSession();
        appendThree();
        manager.acknowledge(session.getId(), 2);
        manager.checkHeartbeat(session.getId(), Duration.ZERO);
        assertEquals(SessionState.RECONNECTING, manager.getSession(session.getId()).getState());
        List<VoiceSession.Segment> replay = manager.reconnect(session.getId());
        assertEquals(1, replay.size());
        assertEquals(3, replay.get(0).sequence());
        assertEquals("goodbye", replay.get(0).payload());
        assertEquals(SessionState.ACTIVE, manager.getSession(session.getId()).getState());
    }

    @Test
    void reconnectWithNothingUnackedReplaysNothing() {
        activeSession();
        appendThree();
        manager.acknowledge(session.getId(), 3);
        manager.checkHeartbeat(session.getId(), Duration.ZERO);
        assertTrue(manager.reconnect(session.getId()).isEmpty());
    }

    @Test
    void tooManyMissedHeartbeatsFailTheSession() {
        activeSession();
        for (int i = 0; i < 4; i++) {
            manager.checkHeartbeat(session.getId(), Duration.ZERO);
            if (i < 3) {
                manager.reconnect(session.getId());
            }
        }
        assertEquals(SessionState.RECONNECTING, manager.getSession(session.getId()).getState());
        assertThrows(IllegalStateException.class, () -> manager.reconnect(session.getId()));
        assertEquals(SessionState.FAILED, manager.getSession(session.getId()).getState());
        assertThrows(IllegalStateException.class, () -> manager.reconnect(session.getId()));
    }

    @Test
    void checkpointThenCrashRecoveryReplaysAfterCheckpointOnly() {
        activeSession();
        appendThree();
        manager.acknowledge(session.getId(), 2);
        assertEquals(2, manager.checkpoint(session.getId()));
        manager.appendSegment(session.getId(), "one more");
        List<VoiceSession.Segment> replay = manager.crashRecover(session.getId());
        assertEquals(2, replay.size());
        assertEquals(3, replay.get(0).sequence());
        assertEquals(4, replay.get(1).sequence());
        assertEquals(SessionState.ACTIVE, manager.getSession(session.getId()).getState());
    }

    @Test
    void degradeKeepsSessionUpInTextOnlyMode() {
        activeSession();
        VoiceSession degraded = manager.degrade(session.getId(), "speech model unavailable");
        assertEquals(SessionState.DEGRADED, degraded.getState());
        assertEquals(VoiceSession.DegradationMode.TEXT_ONLY, degraded.getDegradationMode());
        assertEquals(1, manager.appendSegment(session.getId(), "dictation still works"));
        VoiceSession restored = manager.restore(session.getId());
        assertEquals(SessionState.ACTIVE, restored.getState());
        assertEquals(VoiceSession.DegradationMode.FULL, restored.getDegradationMode());
    }

    @Test
    void failoverMovesSessionToFailoverRegionAndReplays() {
        activeSession();
        appendThree();
        manager.acknowledge(session.getId(), 1);
        VoiceSession moved = manager.failover(session.getId());
        assertEquals("us-east-1", moved.getActiveRegion());
        assertEquals(SessionState.RECONNECTING, moved.getState());
        List<VoiceSession.Segment> replay = manager.reconnect(session.getId());
        assertEquals(2, replay.size());
        assertEquals(2, replay.get(0).sequence());
    }

    @Test
    void closedSessionRejectsNewSegments() {
        activeSession();
        manager.close(session.getId());
        assertEquals(SessionState.CLOSED, manager.getSession(session.getId()).getState());
        assertThrows(IllegalStateException.class,
                () -> manager.appendSegment(session.getId(), "too late"));
    }

    @Test
    void unknownSessionThrows() {
        assertThrows(java.util.NoSuchElementException.class,
                () -> manager.getSession("VS-no-such-session"));
    }
}
