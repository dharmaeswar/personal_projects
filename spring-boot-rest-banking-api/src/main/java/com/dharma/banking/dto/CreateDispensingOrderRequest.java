package com.dharma.banking.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

public class CreateDispensingOrderRequest {
    @NotBlank(message = "orderReference is required")
    private String orderReference;

    @NotBlank(message = "drugName is required")
    private String drugName;

    @NotNull(message = "doseActivityMbq is required")
    @DecimalMin(value = "0.01", message = "doseActivityMbq must be at least 0.01")
    private BigDecimal doseActivityMbq;

    @Min(value = 1, message = "quantity must be at least 1")
    private int quantity;

    @NotBlank(message = "destinationSite is required")
    private String destinationSite;

    /** Client-supplied idempotency key: replaying the same key returns the original order. */
    private String idempotencyKey;

    public String getOrderReference() { return orderReference; }
    public void setOrderReference(String orderReference) { this.orderReference = orderReference; }
    public String getDrugName() { return drugName; }
    public void setDrugName(String drugName) { this.drugName = drugName; }
    public BigDecimal getDoseActivityMbq() { return doseActivityMbq; }
    public void setDoseActivityMbq(BigDecimal doseActivityMbq) { this.doseActivityMbq = doseActivityMbq; }
    public int getQuantity() { return quantity; }
    public void setQuantity(int quantity) { this.quantity = quantity; }
    public String getDestinationSite() { return destinationSite; }
    public void setDestinationSite(String destinationSite) { this.destinationSite = destinationSite; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
