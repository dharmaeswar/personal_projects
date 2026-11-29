package com.dharma.mortgage.model;

import java.time.LocalDateTime;

/**
 * One entry in a reward account's ledger. Points are whole numbers — never
 * fractional — and every entry records the balance after it was applied, so
 * the ledger replays to the current balance. The label names the activity
 * that earned the points or the reward they were redeemed for; it never
 * contains agent names or other personal data.
 */
public class RewardLedgerEntry {
    public enum EntryType {
        EARN,
        REDEEM
    }

    private final EntryType type;
    private final long points;
    private final String label;
    private final long balanceAfter;
    private final LocalDateTime createdAt;

    public RewardLedgerEntry(EntryType type, long points, String label, long balanceAfter) {
        this.type = type;
        this.points = points;
        this.label = label;
        this.balanceAfter = balanceAfter;
        this.createdAt = LocalDateTime.now();
    }

    public EntryType getType() { return type; }
    public long getPoints() { return points; }
    public String getLabel() { return label; }
    public long getBalanceAfter() { return balanceAfter; }
    public LocalDateTime getCreatedAt() { return createdAt; }
}
