package com.dharma.banking.legal;

public class LegalContractNotFoundException extends RuntimeException {
    public LegalContractNotFoundException(String id) {
        super("Legal contract not found: " + id);
    }
}
