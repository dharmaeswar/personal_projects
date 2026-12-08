package com.dharma.telecom.order.exception;

/** A malformed request (bad paging, bad input) — maps to HTTP 400. */
public class BadRequestException extends RuntimeException {
    public BadRequestException(String message) {
        super(message);
    }
}
