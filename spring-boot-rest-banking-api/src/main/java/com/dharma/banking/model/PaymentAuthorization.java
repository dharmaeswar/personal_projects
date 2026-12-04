package com.dharma.banking.model;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/**
 * A card-payment authorization against one account. Lifecycle:
 * AUTHORIZED (funds held) -> CAPTURED (funds settled) or VOIDED (hold released).
 * A request that exceeds the available balance is recorded as DECLINED instead of
 * throwing, because a decline is a normal business outcome for a payments service.
 * Money is always BigDecimal, scale 2 — never double.
 */
public class PaymentAuthorization {
    public enum Status { AUTHORIZED, CAPTURED, DECLINED, VOIDED }

    private final String id;
    private final String accountId;
    private final BigDecimal amount;
    private final String currency;
    private final String merchant;
    private final String idempotencyKey;
    private final Instant createdAt;
    private Status status;

    public PaymentAuthorization(String accountId, BigDecimal amount, String currency,
            String merchant, String idempotencyKey, Status status) {
        this.id = UUID.randomUUID().toString();
        this.accountId = accountId;
        this.amount = amount;
        this.currency = currency;
        this.merchant = merchant;
        this.idempotencyKey = idempotencyKey;
        this.status = status;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public BigDecimal getAmount() { return amount; }
    public String getCurrency() { return currency; }
    public String getMerchant() { return merchant; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public Instant getCreatedAt() { return createdAt; }
    public Status getStatus() { return status; }
    public void setStatus(Status status) { this.status = status; }
}
