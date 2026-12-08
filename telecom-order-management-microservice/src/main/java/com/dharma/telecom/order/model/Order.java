package com.dharma.telecom.order.model;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/** A business customer order moving through the fulfilment workflow. */
public class Order {
    private final String id;
    private final String customerId;
    private final List<OrderLine> lines;
    private final String idempotencyKey;
    private final Instant createdAt;
    private OrderStatus status;
    private String failureReason;
    private int provisionAttempts;
    private Instant updatedAt;

    public Order(String customerId, List<OrderLine> lines, String idempotencyKey) {
        this.id = UUID.randomUUID().toString();
        this.customerId = customerId;
        this.lines = new ArrayList<>(lines);
        this.idempotencyKey = idempotencyKey;
        this.status = OrderStatus.CREATED;
        this.createdAt = Instant.now();
        this.updatedAt = createdAt;
        this.provisionAttempts = 0;
    }

    public String getId() {
        return id;
    }

    public String getCustomerId() {
        return customerId;
    }

    public List<OrderLine> getLines() {
        return List.copyOf(lines);
    }

    public String getIdempotencyKey() {
        return idempotencyKey;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public OrderStatus getStatus() {
        return status;
    }

    public void setStatus(OrderStatus status) {
        this.status = status;
        this.updatedAt = Instant.now();
    }

    public String getFailureReason() {
        return failureReason;
    }

    public void setFailureReason(String failureReason) {
        this.failureReason = failureReason;
    }

    public int getProvisionAttempts() {
        return provisionAttempts;
    }

    public void incrementProvisionAttempts() {
        this.provisionAttempts++;
    }

    public void resetProvisionAttempts() {
        this.provisionAttempts = 0;
    }

    public Instant getUpdatedAt() {
        return updatedAt;
    }

    public BigDecimal totalAmount() {
        return lines.stream()
                .map(OrderLine::lineTotal)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
    }
}
