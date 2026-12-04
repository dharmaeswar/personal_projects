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
    /** Network the authorization was routed to (LOCAL when no card was presented). */
    private final String network;
    /** Masked card number (last four digits only), or null when no card was presented. */
    private final String maskedPan;
    /** Why a DECLINED authorization was declined (INSUFFICIENT_FUNDS, UNSUPPORTED_NETWORK), null otherwise. */
    private final String reason;
    private Status status;

    public PaymentAuthorization(String accountId, BigDecimal amount, String currency,
            String merchant, String idempotencyKey, Status status) {
        this(accountId, amount, currency, merchant, idempotencyKey, status,
                "LOCAL", null, null);
    }

    public PaymentAuthorization(String accountId, BigDecimal amount, String currency,
            String merchant, String idempotencyKey, Status status,
            String network, String maskedPan, String reason) {
        this.id = UUID.randomUUID().toString();
        this.accountId = accountId;
        this.amount = amount;
        this.currency = currency;
        this.merchant = merchant;
        this.idempotencyKey = idempotencyKey;
        this.status = status;
        this.network = network;
        this.maskedPan = maskedPan;
        this.reason = reason;
        this.createdAt = Instant.now();
    }

    public String getNetwork() { return network; }
    public String getMaskedPan() { return maskedPan; }
    public String getReason() { return reason; }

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
