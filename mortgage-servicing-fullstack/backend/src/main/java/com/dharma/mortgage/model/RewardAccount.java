package com.dharma.mortgage.model;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/**
 * A field agent's rewards account for the Field Rewards portfolio. Points
 * are earned for completed field activities and redeemed for rewards; the
 * tier follows lifetime points earned, so a redemption never drops the tier.
 * State only moves inside
 * {@link com.dharma.mortgage.service.RewardService}, and an earn with an
 * idempotency key that was already used returns the account unchanged
 * instead of crediting twice. No real agent data is involved: every field
 * here is demo input.
 */
public class RewardAccount {
    private final String id;
    private final String agentId;
    private final String displayName;
    private long pointsBalance;
    private long lifetimePoints;
    private final List<RewardLedgerEntry> ledger = new ArrayList<>();
    private final Set<String> usedIdempotencyKeys = new HashSet<>();

    public RewardAccount(String agentId, String displayName) {
        this.id = UUID.randomUUID().toString();
        this.agentId = agentId;
        this.displayName = displayName;
        this.pointsBalance = 0;
        this.lifetimePoints = 0;
    }

    public String getId() { return id; }
    public String getAgentId() { return agentId; }
    public String getDisplayName() { return displayName; }
    public synchronized long getPointsBalance() { return pointsBalance; }
    public synchronized long getLifetimePoints() { return lifetimePoints; }

    public synchronized RewardTier getTier() {
        return RewardTier.forLifetimePoints(lifetimePoints);
    }

    public synchronized List<RewardLedgerEntry> getLedger() {
        return Collections.unmodifiableList(new ArrayList<>(ledger));
    }

    /**
     * Credits points for a completed activity. A replayed idempotency key
     * is a no-op and returns false, so a retried request cannot double-credit.
     * An earn without a key always credits and returns true.
     */
    public synchronized boolean earn(long points, String activity, String idempotencyKey) {
        if (idempotencyKey != null && !usedIdempotencyKeys.add(idempotencyKey)) {
            return false;
        }
        pointsBalance += points;
        lifetimePoints += points;
        ledger.add(new RewardLedgerEntry(RewardLedgerEntry.EntryType.EARN,
                points, activity, pointsBalance));
        return true;
    }

    /** Redeems points for a reward. Returns false when the balance is too low. */
    public synchronized boolean redeem(long points, String reward) {
        if (points > pointsBalance) {
            return false;
        }
        pointsBalance -= points;
        ledger.add(new RewardLedgerEntry(RewardLedgerEntry.EntryType.REDEEM,
                points, reward, pointsBalance));
        return true;
    }
}
