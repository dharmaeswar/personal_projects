package com.dharma.storeops.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

public class AdjustInventoryRequest {
    public enum AdjustmentType {
        RECEIVE,
        WRITE_OFF,
        COUNT
    }

    @NotBlank
    private String sku;
    @NotNull
    private AdjustmentType type;
    private int quantity;

    public String getSku() { return sku; }
    public void setSku(String sku) { this.sku = sku; }
    public AdjustmentType getType() { return type; }
    public void setType(AdjustmentType type) { this.type = type; }
    public int getQuantity() { return quantity; }
    public void setQuantity(int quantity) { this.quantity = quantity; }
}
