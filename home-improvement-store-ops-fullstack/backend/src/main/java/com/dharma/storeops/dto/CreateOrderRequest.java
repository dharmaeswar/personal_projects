package com.dharma.storeops.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import java.util.List;

public class CreateOrderRequest {
    @NotBlank
    private String storeId;
    @NotBlank
    private String customerName;
    @NotEmpty
    @Valid
    private List<CreateOrderLineRequest> lines;
    @NotBlank
    private String idempotencyKey;

    public String getStoreId() { return storeId; }
    public void setStoreId(String storeId) { this.storeId = storeId; }
    public String getCustomerName() { return customerName; }
    public void setCustomerName(String customerName) { this.customerName = customerName; }
    public List<CreateOrderLineRequest> getLines() { return lines; }
    public void setLines(List<CreateOrderLineRequest> lines) { this.lines = lines; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
