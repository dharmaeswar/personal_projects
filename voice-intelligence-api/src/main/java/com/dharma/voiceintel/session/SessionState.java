package com.dharma.voiceintel.session;

/** Lifecycle of a live voice session (voice-to-voice call, dictation, meeting transcription). */
public enum SessionState {
    CONNECTING,
    ACTIVE,
    RECONNECTING,
    DEGRADED,
    RECOVERING,
    CLOSED,
    FAILED
}
