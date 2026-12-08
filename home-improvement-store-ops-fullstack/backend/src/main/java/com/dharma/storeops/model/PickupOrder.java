package com.dharma.storeops.model;

import java.math.BigDecimal;
import java.util.List;

public class PickupOrder {
    private String id;
    private String storeId;
    private String customerName;
    private List<OrderLine> lines;
    private BigDecimal total;
    private OrderStatus status;
    private String idempotencyKey;

    public PickupOrder() {
    }

    public PickupOrder(String id, String storeId, String customerName, List<OrderLine> lines,
                       BigDecimal total, OrderStatus status, String idempotencyKey) {
        this.id = id;
        this.storeId = storeId;
        this.customerName = customerName;
        this.lines = lines;
        this.total = total;
        this.status = status;
        this.idempotencyKey = idempotencyKey;
    }

    public String getId() { return id; }
    public void setId(String id) { this.id = id; }
    public String getStoreId() { return storeId; }
    public void setStoreId(String storeId) { this.storeId = storeId; }
    public String getCustomerName() { return customerName; }
    public void setCustomerName(String customerName) { this.customerName = customerName; }
    public List<OrderLine> getLines() { return lines; }
    public void setLines(List<OrderLine> lines) { this.lines = lines; }
    public BigDecimal getTotal() { return total; }
    public void setTotal(BigDecimal total) { this.total = total; }
    public OrderStatus getStatus() { return status; }
    public void setStatus(OrderStatus status) { this.status = status; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
