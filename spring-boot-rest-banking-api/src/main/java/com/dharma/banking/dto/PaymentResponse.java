package com.dharma.banking.dto;

import com.dharma.banking.model.PaymentAuthorization;
import java.math.BigDecimal;
import java.time.Instant;

public class PaymentResponse {
    private final String id;
    private final String accountId;
    private final BigDecimal amount;
    private final String currency;
    private final String merchant;
    private final String status;
    private final Instant createdAt;

    public PaymentResponse(PaymentAuthorization payment) {
        this.id = payment.getId();
        this.accountId = payment.getAccountId();
        this.amount = payment.getAmount();
        this.currency = payment.getCurrency();
        this.merchant = payment.getMerchant();
        this.status = payment.getStatus().name();
        this.createdAt = payment.getCreatedAt();
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public BigDecimal getAmount() { return amount; }
    public String getCurrency() { return currency; }
    public String getMerchant() { return merchant; }
    public String getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
}
