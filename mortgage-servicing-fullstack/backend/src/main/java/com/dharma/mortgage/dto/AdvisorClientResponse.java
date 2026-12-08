package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.AdvisorClient;
import com.dharma.mortgage.model.RiskProfile;
import java.math.BigDecimal;
import java.time.LocalDate;

public class AdvisorClientResponse {
    private final String id;
    private final String advisorId;
    private final String clientName;
    private final String email;
    private final RiskProfile riskProfile;
    private final BigDecimal totalAssets;
    private final int accountCount;
    private final LocalDate lastReviewDate;
    private final boolean reviewDue;

    public AdvisorClientResponse(AdvisorClient client) {
        this.id = client.getId();
        this.advisorId = client.getAdvisorId();
        this.clientName = client.getClientName();
        this.email = client.getEmail();
        this.riskProfile = client.getRiskProfile();
        this.totalAssets = client.getTotalAssets();
        this.accountCount = client.getAccountCount();
        this.lastReviewDate = client.getLastReviewDate();
        this.reviewDue = client.isReviewDue();
    }

    public String getId() { return id; }
    public String getAdvisorId() { return advisorId; }
    public String getClientName() { return clientName; }
    public String getEmail() { return email; }
    public RiskProfile getRiskProfile() { return riskProfile; }
    public BigDecimal getTotalAssets() { return totalAssets; }
    public int getAccountCount() { return accountCount; }
    public LocalDate getLastReviewDate() { return lastReviewDate; }
    public boolean isReviewDue() { return reviewDue; }
}
