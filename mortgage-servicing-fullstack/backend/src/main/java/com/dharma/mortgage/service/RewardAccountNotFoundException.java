package com.dharma.mortgage.service;

public class RewardAccountNotFoundException extends RuntimeException {
    public RewardAccountNotFoundException(String id) {
        super("Reward account not found: " + id);
    }
}
