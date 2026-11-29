package com.dharma.mortgage.service;

public class InsufficientPointsException extends RuntimeException {
    public InsufficientPointsException(long requested, long balance) {
        super("Redemption of " + requested + " points exceeds the balance of "
                + balance + " points");
    }
}
