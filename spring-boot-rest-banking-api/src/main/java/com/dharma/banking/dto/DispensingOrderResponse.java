package com.dharma.banking.dto;

import com.dharma.banking.pharmacy.DispensingOrder;
import java.math.BigDecimal;
import java.time.Instant;

public class DispensingOrderResponse {
    private final String id;
    private final String orderReference;
    private final String drugName;
    private final BigDecimal doseActivityMbq;
    private final int quantity;
    private final String destinationSite;
    private final String status;
    private final Instant createdAt;
    private final Instant updatedAt;

    public DispensingOrderResponse(DispensingOrder order) {
        this.id = order.getId();
        this.orderReference = order.getOrderReference();
        this.drugName = order.getDrugName();
        this.doseActivityMbq = order.getDoseActivityMbq();
        this.quantity = order.getQuantity();
        this.destinationSite = order.getDestinationSite();
        this.status = order.getStatus().name();
        this.createdAt = order.getCreatedAt();
        this.updatedAt = order.getUpdatedAt();
    }

    public String getId() { return id; }
    public String getOrderReference() { return orderReference; }
    public String getDrugName() { return drugName; }
    public BigDecimal getDoseActivityMbq() { return doseActivityMbq; }
    public int getQuantity() { return quantity; }
    public String getDestinationSite() { return destinationSite; }
    public String getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
