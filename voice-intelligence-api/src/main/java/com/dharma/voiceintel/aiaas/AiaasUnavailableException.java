package com.dharma.voiceintel.aiaas;

/** Thrown when the speech/AI provider cannot serve a request (outage, timeout, 5xx). */
public class AiaasUnavailableException extends RuntimeException {
    public AiaasUnavailableException(String message) {
        super(message);
    }
}
