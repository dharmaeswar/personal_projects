package com.dharma.banking.rewards;

/** Thrown when a rewards account id has no matching account. Maps to HTTP 404. */
public class RewardAccountNotFoundException extends RuntimeException {
    public RewardAccountNotFoundException(String accountId) {
        super("Rewards account not found: " + accountId);
    }
}
