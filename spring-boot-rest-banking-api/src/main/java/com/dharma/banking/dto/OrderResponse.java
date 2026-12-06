package com.dharma.banking.dto;

import com.dharma.banking.model.Order;
import java.math.BigDecimal;
import java.time.Instant;

public class OrderResponse {
    private final String id;
    private final String cartId;
    private final String accountId;
    private final BigDecimal total;
    private final String currency;
    private final String paymentMethod;
    private final String paymentRef;
    private final String paymentId;
    private final String status;
    private final Instant createdAt;

    public OrderResponse(Order order) {
        this.id = order.getId();
        this.cartId = order.getCartId();
        this.accountId = order.getAccountId();
        this.total = order.getTotal();
        this.currency = order.getCurrency();
        this.paymentMethod = order.getPaymentMethod();
        this.paymentRef = order.getPaymentRef();
        this.paymentId = order.getPaymentId();
        this.status = order.getStatus().name();
        this.createdAt = order.getCreatedAt();
    }

    public String getId() { return id; }
    public String getCartId() { return cartId; }
    public String getAccountId() { return accountId; }
    public BigDecimal getTotal() { return total; }
    public String getCurrency() { return currency; }
    public String getPaymentMethod() { return paymentMethod; }
    public String getPaymentRef() { return paymentRef; }
    public String getPaymentId() { return paymentId; }
    public String getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
}
