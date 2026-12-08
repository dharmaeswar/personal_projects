package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.SettlementInstruction;
import com.dharma.mortgage.model.SettlementStatus;
import java.math.BigDecimal;
import java.time.LocalDate;

public class SettlementResponse {
    private final String id;
    private final String holdingId;
    private final BigDecimal quantity;
    private final LocalDate settlementDate;
    private final SettlementStatus status;
    private final String failureReason;

    public SettlementResponse(SettlementInstruction instruction) {
        this.id = instruction.getId();
        this.holdingId = instruction.getHoldingId();
        this.quantity = instruction.getQuantity();
        this.settlementDate = instruction.getSettlementDate();
        this.status = instruction.getStatus();
        this.failureReason = instruction.getFailureReason();
    }

    public String getId() { return id; }
    public String getHoldingId() { return holdingId; }
    public BigDecimal getQuantity() { return quantity; }
    public LocalDate getSettlementDate() { return settlementDate; }
    public SettlementStatus getStatus() { return status; }
    public String getFailureReason() { return failureReason; }
}
