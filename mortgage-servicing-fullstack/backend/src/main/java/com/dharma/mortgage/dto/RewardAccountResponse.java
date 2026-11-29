package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.RewardAccount;
import com.dharma.mortgage.model.RewardLedgerEntry;
import com.dharma.mortgage.model.RewardTier;
import java.util.List;

public class RewardAccountResponse {
    private final String id;
    private final String agentId;
    private final String displayName;
    private final long pointsBalance;
    private final long lifetimePoints;
    private final RewardTier tier;
    private final List<RewardLedgerEntry> ledger;

    public RewardAccountResponse(RewardAccount account) {
        this.id = account.getId();
        this.agentId = account.getAgentId();
        this.displayName = account.getDisplayName();
        this.pointsBalance = account.getPointsBalance();
        this.lifetimePoints = account.getLifetimePoints();
        this.tier = account.getTier();
        this.ledger = account.getLedger();
    }

    public String getId() { return id; }
    public String getAgentId() { return agentId; }
    public String getDisplayName() { return displayName; }
    public long getPointsBalance() { return pointsBalance; }
    public long getLifetimePoints() { return lifetimePoints; }
    public RewardTier getTier() { return tier; }
    public List<RewardLedgerEntry> getLedger() { return ledger; }
}
