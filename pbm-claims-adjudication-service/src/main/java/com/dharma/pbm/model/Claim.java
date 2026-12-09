package com.dharma.pbm.model;

import java.math.BigDecimal;
import java.time.LocalDate;

public class Claim {

    public enum Status {
        RECEIVED, APPROVED, DENIED
    }

    private final String claimId;
    private final String memberId;
    private final String ndc;
    private final int quantity;
    private final int daysSupply;
    private final BigDecimal amount;
    private final LocalDate fillDate;
    private Status status;
    private String decisionReason;

    public Claim(String claimId, String memberId, String ndc, int quantity,
                 int daysSupply, BigDecimal amount, LocalDate fillDate) {
        this.claimId = claimId;
        this.memberId = memberId;
        this.ndc = ndc;
        this.quantity = quantity;
        this.daysSupply = daysSupply;
        this.amount = amount;
        this.fillDate = fillDate;
        this.status = Status.RECEIVED;
    }

    public String getClaimId() { return claimId; }
    public String getMemberId() { return memberId; }
    public String getNdc() { return ndc; }
    public int getQuantity() { return quantity; }
    public int getDaysSupply() { return daysSupply; }
    public BigDecimal getAmount() { return amount; }
    public LocalDate getFillDate() { return fillDate; }
    public Status getStatus() { return status; }
    public String getDecisionReason() { return decisionReason; }

    public void setStatus(Status status) { this.status = status; }
    public void setDecisionReason(String decisionReason) { this.decisionReason = decisionReason; }
}
