package com.dharma.mortgage.service;

public class SecurityEventNotFoundException extends RuntimeException {
    public SecurityEventNotFoundException(String id) {
        super("Security event not found: " + id);
    }
}
