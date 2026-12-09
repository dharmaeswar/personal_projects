package com.dharma.banking.dto;

import com.dharma.banking.rewards.RewardAccount;
import java.time.Instant;

public class RewardAccountResponse {
    private final String id;
    private final String advisorReference;
    private final long pointsBalance;
    private final String tier;
    private final Instant createdAt;
    private final Instant updatedAt;

    public RewardAccountResponse(RewardAccount account) {
        this.id = account.getId();
        this.advisorReference = account.getAdvisorReference();
        this.pointsBalance = account.getPointsBalance();
        this.tier = account.getTier().name();
        this.createdAt = account.getCreatedAt();
        this.updatedAt = account.getUpdatedAt();
    }

    public String getId() { return id; }
    public String getAdvisorReference() { return advisorReference; }
    public long getPointsBalance() { return pointsBalance; }
    public String getTier() { return tier; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
