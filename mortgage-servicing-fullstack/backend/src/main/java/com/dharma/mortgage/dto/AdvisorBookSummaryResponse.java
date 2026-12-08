package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.RiskProfile;
import java.math.BigDecimal;
import java.util.Map;

public class AdvisorBookSummaryResponse {
    private final long totalClients;
    private final BigDecimal totalAssets;
    private final Map<RiskProfile, Long> clientsByRiskProfile;
    private final long clientsNeedingReview;

    public AdvisorBookSummaryResponse(long totalClients, BigDecimal totalAssets,
            Map<RiskProfile, Long> clientsByRiskProfile, long clientsNeedingReview) {
        this.totalClients = totalClients;
        this.totalAssets = totalAssets;
        this.clientsByRiskProfile = clientsByRiskProfile;
        this.clientsNeedingReview = clientsNeedingReview;
    }

    public long getTotalClients() { return totalClients; }
    public BigDecimal getTotalAssets() { return totalAssets; }
    public Map<RiskProfile, Long> getClientsByRiskProfile() { return clientsByRiskProfile; }
    public long getClientsNeedingReview() { return clientsNeedingReview; }
}
