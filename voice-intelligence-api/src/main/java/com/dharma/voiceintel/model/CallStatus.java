package com.dharma.voiceintel.model;

/** Lifecycle of a call inside the service. */
public enum CallStatus {
    RECEIVED,
    TRANSCRIBING,
    ANALYZING,
    READY,
    FAILED
}
