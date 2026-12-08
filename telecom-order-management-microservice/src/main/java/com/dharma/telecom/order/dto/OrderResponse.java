package com.dharma.telecom.order.dto;

import com.dharma.telecom.order.model.Order;
import com.dharma.telecom.order.model.OrderStatus;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

public record OrderResponse(String id, String customerId, OrderStatus status,
                            List<LineView> lines, BigDecimal totalAmount,
                            String failureReason, int provisionAttempts,
                            Instant createdAt, Instant updatedAt) {

    public record LineView(String planCode, int quantity, BigDecimal unitPrice, BigDecimal lineTotal) {
    }

    public static OrderResponse from(Order order) {
        return new OrderResponse(
                order.getId(), order.getCustomerId(), order.getStatus(),
                order.getLines().stream()
                        .map(l -> new LineView(l.getPlanCode(), l.getQuantity(),
                                l.getUnitPrice(), l.lineTotal()))
                        .toList(),
                order.totalAmount(), order.getFailureReason(),
                order.getProvisionAttempts(), order.getCreatedAt(), order.getUpdatedAt());
    }
}
