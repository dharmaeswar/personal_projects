package com.dharma.banking.rewards;

import java.time.Instant;
import java.util.UUID;

/**
 * A field-rewards points account for one financial advisor, modelled on the
 * Field Rewards portfolio: advisors earn points for qualifying activity and
 * redeem them for rewards. All data is synthetic demo data: the advisor
 * reference is a de-identified string, never a real person, and no real
 * advisor, client, or rewards data is used.
 *
 * Tiers are derived from the lifetime points balance: BRONZE below 1,000,
 * SILVER from 1,000 to 4,999, GOLD at 5,000 and above. Points are whole
 * numbers (long), never money, so no BigDecimal money rules apply here.
 */
public class RewardAccount {
    public enum Tier {
        BRONZE, SILVER, GOLD
    }

    private final String id;
    private final String advisorReference;
    private long pointsBalance;
    private final Instant createdAt;
    private Instant updatedAt;

    public RewardAccount(String advisorReference) {
        this.id = UUID.randomUUID().toString();
        this.advisorReference = advisorReference;
        this.pointsBalance = 0L;
        this.createdAt = Instant.now();
        this.updatedAt = createdAt;
    }

    public String getId() { return id; }
    public String getAdvisorReference() { return advisorReference; }
    public synchronized long getPointsBalance() { return pointsBalance; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }

    /** Tier derived from the current balance; recomputed on every read. */
    public synchronized Tier getTier() {
        if (pointsBalance >= 5000L) {
            return Tier.GOLD;
        }
        if (pointsBalance >= 1000L) {
            return Tier.SILVER;
        }
        return Tier.BRONZE;
    }

    /** Adds earned points. Caller validates the amount is positive. */
    public synchronized void earn(long points) {
        this.pointsBalance += points;
        this.updatedAt = Instant.now();
    }

    /** Removes redeemed points. Caller checks the balance first. */
    public synchronized void redeem(long points) {
        this.pointsBalance -= points;
        this.updatedAt = Instant.now();
    }
}
