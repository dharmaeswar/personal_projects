package com.dharma.pbm.dto;

import com.dharma.pbm.model.Claim;
import java.math.BigDecimal;
import java.time.LocalDate;

public class ClaimResponse {

    private final String claimId;
    private final String ndc;
    private final int quantity;
    private final int daysSupply;
    private final BigDecimal amount;
    private final LocalDate fillDate;
    private final String status;
    private final String decisionReason;

    public ClaimResponse(Claim claim) {
        this.claimId = claim.getClaimId();
        this.ndc = claim.getNdc();
        this.quantity = claim.getQuantity();
        this.daysSupply = claim.getDaysSupply();
        this.amount = claim.getAmount();
        this.fillDate = claim.getFillDate();
        this.status = claim.getStatus().name();
        this.decisionReason = claim.getDecisionReason();
    }

    public String getClaimId() { return claimId; }
    public String getNdc() { return ndc; }
    public int getQuantity() { return quantity; }
    public int getDaysSupply() { return daysSupply; }
    public BigDecimal getAmount() { return amount; }
    public LocalDate getFillDate() { return fillDate; }
    public String getStatus() { return status; }
    public String getDecisionReason() { return decisionReason; }
}
