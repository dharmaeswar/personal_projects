package com.dharma.banking.pharmacy;

public class DispensingOrderNotFoundException extends RuntimeException {
    public DispensingOrderNotFoundException(String id) {
        super("Dispensing order not found: " + id);
    }
}
