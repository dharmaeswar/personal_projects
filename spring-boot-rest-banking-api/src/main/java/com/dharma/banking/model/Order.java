package com.dharma.banking.model;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/**
 * An order placed from a cart. Lifecycle: PLACED (payment authorized, funds held)
 * -> COMPLETED (payment captured, funds settled). A checkout whose authorization
 * is declined records PAYMENT_DECLINED instead of throwing, because a decline is a
 * normal business outcome for a payments service. Money is always BigDecimal, scale 2.
 */
public class Order {
    public enum Status { PLACED, PAYMENT_DECLINED, COMPLETED }

    private final String id;
    private final String cartId;
    private final String accountId;
    private final BigDecimal total;
    private final String currency;
    private final String paymentMethod;
    /** Masked card (last four digits) or wallet reference (last four characters); the full number or token is never stored. */
    private final String paymentRef;
    private final String paymentId;
    private final Instant createdAt;
    private Status status;

    public Order(String cartId, String accountId, BigDecimal total, String currency,
            String paymentMethod, String paymentRef, String paymentId, Status status) {
        this.id = UUID.randomUUID().toString();
        this.cartId = cartId;
        this.accountId = accountId;
        this.total = total;
        this.currency = currency;
        this.paymentMethod = paymentMethod;
        this.paymentRef = paymentRef;
        this.paymentId = paymentId;
        this.status = status;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getCartId() { return cartId; }
    public String getAccountId() { return accountId; }
    public BigDecimal getTotal() { return total; }
    public String getCurrency() { return currency; }
    public String getPaymentMethod() { return paymentMethod; }
    public String getPaymentRef() { return paymentRef; }
    public String getPaymentId() { return paymentId; }
    public Instant getCreatedAt() { return createdAt; }
    public Status getStatus() { return status; }
    public void setStatus(Status status) { this.status = status; }
}
