package com.dharma.mortgage.service;

public class HoldingNotFoundException extends RuntimeException {
    public HoldingNotFoundException(String id) {
        super("Security holding not found: " + id);
    }
}
