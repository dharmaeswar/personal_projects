package com.dharma.mortgage.service;

public class InvalidSettlementStateException extends RuntimeException {
    public InvalidSettlementStateException(String message) {
        super(message);
    }
}
