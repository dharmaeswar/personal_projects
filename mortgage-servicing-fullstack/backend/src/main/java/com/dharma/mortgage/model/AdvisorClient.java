package com.dharma.mortgage.model;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.UUID;

/**
 * One client on an advisor's book: the client an advisor serves, the assets
 * held across the client's accounts, and when the book was last reviewed
 * with that client. Money is always BigDecimal, scale 2 — never double.
 * A review is due when the client has never been reviewed or the last
 * review is more than 365 days old. No real client data is involved: every
 * field here is demo input.
 */
public class AdvisorClient {
    private static final long REVIEW_DUE_DAYS = 365;

    private final String id;
    private final String advisorId;
    private final String clientName;
    private final String email;
    private final RiskProfile riskProfile;
    private final BigDecimal totalAssets;
    private final int accountCount;
    private LocalDate lastReviewDate;

    public AdvisorClient(String advisorId, String clientName, String email,
            RiskProfile riskProfile, BigDecimal totalAssets, int accountCount) {
        this.id = UUID.randomUUID().toString();
        this.advisorId = advisorId;
        this.clientName = clientName;
        this.email = email;
        this.riskProfile = riskProfile;
        this.totalAssets = totalAssets.setScale(2, RoundingMode.HALF_UP);
        this.accountCount = accountCount;
        this.lastReviewDate = null;
    }

    public String getId() { return id; }
    public String getAdvisorId() { return advisorId; }
    public String getClientName() { return clientName; }
    public String getEmail() { return email; }
    public RiskProfile getRiskProfile() { return riskProfile; }
    public BigDecimal getTotalAssets() { return totalAssets; }
    public int getAccountCount() { return accountCount; }
    public synchronized LocalDate getLastReviewDate() { return lastReviewDate; }

    /** A review is due when there is no review on file or the last one is over a year old. */
    public synchronized boolean isReviewDue() {
        return lastReviewDate == null
                || lastReviewDate.isBefore(LocalDate.now().minusDays(REVIEW_DUE_DAYS));
    }

    /** Records a completed review. A future date is rejected, never stored. */
    public synchronized void recordReview(LocalDate reviewDate) {
        if (reviewDate.isAfter(LocalDate.now())) {
            throw new IllegalArgumentException("Review date cannot be in the future");
        }
        this.lastReviewDate = reviewDate;
    }
}
