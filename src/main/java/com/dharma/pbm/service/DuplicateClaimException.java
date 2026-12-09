package com.dharma.pbm.service;

public class DuplicateClaimException extends RuntimeException {
    public DuplicateClaimException(String claimId) {
        super("Duplicate claim id: " + claimId);
    }
}
