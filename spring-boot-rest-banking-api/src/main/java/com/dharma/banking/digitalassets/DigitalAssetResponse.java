package com.dharma.banking.digitalassets;

import com.dharma.banking.digitalassets.DigitalAssetTransfer.AssetType;
import com.dharma.banking.digitalassets.DigitalAssetTransfer.Status;
import java.math.BigDecimal;
import java.time.Instant;

public class DigitalAssetResponse {
    private final String id;
    private final String walletId;
    private final String accountId;
    private final AssetType assetType;
    private final String provider;
    private final BigDecimal amount;
    private final String currency;
    private final Status status;
    private final String reason;
    private final String correlationId;
    private final Instant createdAt;

    public DigitalAssetResponse(DigitalAssetTransfer transfer) {
        this.id = transfer.getId();
        this.walletId = transfer.getWalletId();
        this.accountId = transfer.getAccountId();
        this.assetType = transfer.getAssetType();
        this.provider = transfer.getProvider();
        this.amount = transfer.getAmount();
        this.currency = transfer.getCurrency();
        this.status = transfer.getStatus();
        this.reason = transfer.getReason();
        this.correlationId = transfer.getCorrelationId();
        this.createdAt = transfer.getCreatedAt();
    }

    public String getId() { return id; }
    public String getWalletId() { return walletId; }
    public String getAccountId() { return accountId; }
    public AssetType getAssetType() { return assetType; }
    public String getProvider() { return provider; }
    public BigDecimal getAmount() { return amount; }
    public String getCurrency() { return currency; }
    public Status getStatus() { return status; }
    public String getReason() { return reason; }
    public String getCorrelationId() { return correlationId; }
    public Instant getCreatedAt() { return createdAt; }
}
