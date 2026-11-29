package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.RewardTier;
import java.util.Map;

public class RewardSummaryResponse {
    private final long totalAccounts;
    private final long totalPointsOutstanding;
    private final long totalLifetimePoints;
    private final Map<RewardTier, Long> countsByTier;

    public RewardSummaryResponse(long totalAccounts, long totalPointsOutstanding,
            long totalLifetimePoints, Map<RewardTier, Long> countsByTier) {
        this.totalAccounts = totalAccounts;
        this.totalPointsOutstanding = totalPointsOutstanding;
        this.totalLifetimePoints = totalLifetimePoints;
        this.countsByTier = countsByTier;
    }

    public long getTotalAccounts() { return totalAccounts; }
    public long getTotalPointsOutstanding() { return totalPointsOutstanding; }
    public long getTotalLifetimePoints() { return totalLifetimePoints; }
    public Map<RewardTier, Long> getCountsByTier() { return countsByTier; }
}
