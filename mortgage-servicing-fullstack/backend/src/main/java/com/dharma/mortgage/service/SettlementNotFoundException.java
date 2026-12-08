package com.dharma.mortgage.service;

public class SettlementNotFoundException extends RuntimeException {
    public SettlementNotFoundException(String id) {
        super("Settlement instruction not found: " + id);
    }
}
