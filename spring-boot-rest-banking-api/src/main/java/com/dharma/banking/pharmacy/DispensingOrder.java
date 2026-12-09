package com.dharma.banking.pharmacy;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/**
 * A dispensing order in a pharmacy platform, modelled as the unit of work a
 * legacy monolith function is extracted into a cloud-native service around.
 * All data is synthetic demo data: the order reference is a de-identified
 * string, never a patient name, and no real pharmacy or patient data is used.
 *
 * Lifecycle: RECEIVED -> PREPARED -> QA_RELEASED -> DISPATCHED. An order can
 * be CANCELLED from RECEIVED or PREPARED only; DISPATCHED and CANCELLED are
 * terminal. Every transition is recorded as an append-only event.
 */
public class DispensingOrder {
    public enum Status {
        RECEIVED, PREPARED, QA_RELEASED, DISPATCHED, CANCELLED
    }

    private final String id;
    private final String orderReference;
    private final String drugName;
    private final BigDecimal doseActivityMbq;
    private final int quantity;
    private final String destinationSite;
    private Status status;
    private final Instant createdAt;
    private Instant updatedAt;

    public DispensingOrder(String orderReference, String drugName,
                           BigDecimal doseActivityMbq, int quantity, String destinationSite) {
        this.id = UUID.randomUUID().toString();
        this.orderReference = orderReference;
        this.drugName = drugName;
        this.doseActivityMbq = doseActivityMbq;
        this.quantity = quantity;
        this.destinationSite = destinationSite;
        this.status = Status.RECEIVED;
        this.createdAt = Instant.now();
        this.updatedAt = createdAt;
    }

    public String getId() { return id; }
    public String getOrderReference() { return orderReference; }
    public String getDrugName() { return drugName; }
    public BigDecimal getDoseActivityMbq() { return doseActivityMbq; }
    public int getQuantity() { return quantity; }
    public String getDestinationSite() { return destinationSite; }
    public synchronized Status getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }

    /** Moves the order to the next lifecycle state. Caller enforces legality. */
    public synchronized void advanceTo(Status next) {
        this.status = next;
        this.updatedAt = Instant.now();
    }
}
