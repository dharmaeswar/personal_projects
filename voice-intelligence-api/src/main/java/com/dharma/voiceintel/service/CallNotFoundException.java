package com.dharma.voiceintel.service;

/** Thrown when a call id does not exist; mapped to HTTP 404. */
public class CallNotFoundException extends RuntimeException {
    public CallNotFoundException(String id) {
        super("Call not found: " + id);
    }
}
