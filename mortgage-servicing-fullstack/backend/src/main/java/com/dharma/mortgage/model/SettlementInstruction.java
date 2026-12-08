package com.dharma.mortgage.model;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.UUID;

/**
 * A settlement instruction against a custody holding: move a quantity of
 * the held security on a settlement date. The state machine is
 * PENDING -&gt; SETTLED or PENDING -&gt; FAILED; SETTLED and FAILED are
 * terminal, so a settled or failed instruction can never change again.
 * The settlement date cannot be in the past.
 */
public class SettlementInstruction {
    private final String id;
    private final String holdingId;
    private final BigDecimal quantity;
    private final LocalDate settlementDate;
    private SettlementStatus status;
    private String failureReason;

    public SettlementInstruction(String holdingId, BigDecimal quantity,
            LocalDate settlementDate) {
        if (quantity == null || quantity.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException("Quantity must be positive");
        }
        if (settlementDate == null || settlementDate.isBefore(LocalDate.now())) {
            throw new IllegalArgumentException("Settlement date cannot be in the past");
        }
        this.id = UUID.randomUUID().toString();
        this.holdingId = holdingId;
        this.quantity = quantity;
        this.settlementDate = settlementDate;
        this.status = SettlementStatus.PENDING;
        this.failureReason = null;
    }

    public String getId() { return id; }
    public String getHoldingId() { return holdingId; }
    public BigDecimal getQuantity() { return quantity; }
    public LocalDate getSettlementDate() { return settlementDate; }
    public synchronized SettlementStatus getStatus() { return status; }
    public synchronized String getFailureReason() { return failureReason; }

    /** Settles the instruction. Only a pending instruction can settle. */
    public synchronized void settle() {
        if (status != SettlementStatus.PENDING) {
            throw new IllegalStateException(
                    "Only a pending instruction can be settled");
        }
        this.status = SettlementStatus.SETTLED;
    }

    /** Fails the instruction with a reason. Only a pending instruction can fail. */
    public synchronized void fail(String reason) {
        if (status != SettlementStatus.PENDING) {
            throw new IllegalStateException(
                    "Only a pending instruction can be failed");
        }
        this.status = SettlementStatus.FAILED;
        this.failureReason = reason;
    }
}
