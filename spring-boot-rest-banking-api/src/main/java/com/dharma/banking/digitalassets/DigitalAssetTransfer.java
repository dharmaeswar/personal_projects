package com.dharma.banking.digitalassets;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/**
 * One digital-asset movement: a tokenized deposit or stablecoin minted against a
 * bank account, transferred between wallets, or burned back into the account.
 * Lifecycle: MINTED -> TRANSFERRED (any number of hops) -> BURNED. A request that
 * exceeds the wallet balance or the backing account's available balance is
 * recorded as FAILED instead of throwing, because a failed movement is a normal
 * business outcome for a custody-facing service, and the failed record is what
 * reconciliation and the audit log need to see.
 *
 * Money is always BigDecimal, scale 2 — never double. The provider is the
 * third-party SaaS custody/digital-asset provider this movement was routed
 * through; the value is a stand-in name ("CUSTODY-PROVIDER-A"), not a real
 * vendor integration — no live custody or blockchain connection exists here.
 * The correlationId is the end-to-end transaction identifier the JD asks for:
 * every event and every reconciliation row for one movement shares it.
 */
public class DigitalAssetTransfer {
    public enum AssetType { TOKENIZED_DEPOSIT, STABLECOIN }
    public enum Status { MINTED, TRANSFERRED, BURNED, FAILED }

    private final String id;
    private final String walletId;
    private final String accountId;
    private final AssetType assetType;
    private final String provider;
    private final BigDecimal amount;
    private final String currency;
    private final String idempotencyKey;
    private final String correlationId;
    private final Instant createdAt;
    /** Why a FAILED transfer failed (INSUFFICIENT_WALLET_BALANCE, INSUFFICIENT_ACCOUNT_FUNDS), null otherwise. */
    private final String reason;
    private Status status;

    public DigitalAssetTransfer(String walletId, String accountId, AssetType assetType,
            String provider, BigDecimal amount, String currency, String idempotencyKey,
            String correlationId, Status status, String reason) {
        this.id = UUID.randomUUID().toString();
        this.walletId = walletId;
        this.accountId = accountId;
        this.assetType = assetType;
        this.provider = provider;
        this.amount = amount;
        this.currency = currency;
        this.idempotencyKey = idempotencyKey;
        this.correlationId = correlationId;
        this.status = status;
        this.reason = reason;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getWalletId() { return walletId; }
    public String getAccountId() { return accountId; }
    public AssetType getAssetType() { return assetType; }
    public String getProvider() { return provider; }
    public BigDecimal getAmount() { return amount; }
    public String getCurrency() { return currency; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public String getCorrelationId() { return correlationId; }
    public Instant getCreatedAt() { return createdAt; }
    public String getReason() { return reason; }
    public Status getStatus() { return status; }
    public void setStatus(Status status) { this.status = status; }
}
