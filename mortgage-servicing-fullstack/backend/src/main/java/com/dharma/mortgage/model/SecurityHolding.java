package com.dharma.mortgage.model;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.UUID;

/**
 * One position in a custody account: a security identified by CUSIP, the
 * quantity held, and its market value. Money is always BigDecimal, scale 2
 * — never double. Quantity must be positive and market value cannot be
 * negative; both are checked here so no layer can store a bad holding.
 * All data is synthetic demo data; no real custody account is involved.
 */
public class SecurityHolding {
    private final String id;
    private final String accountId;
    private final String cusip;
    private final String securityName;
    private final AssetClass assetClass;
    private final BigDecimal quantity;
    private final BigDecimal marketValue;

    public SecurityHolding(String accountId, String cusip, String securityName,
            AssetClass assetClass, BigDecimal quantity, BigDecimal marketValue) {
        if (cusip == null || cusip.length() != 9) {
            throw new IllegalArgumentException("CUSIP must be exactly 9 characters");
        }
        if (quantity == null || quantity.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException("Quantity must be positive");
        }
        if (marketValue == null || marketValue.compareTo(BigDecimal.ZERO) < 0) {
            throw new IllegalArgumentException("Market value cannot be negative");
        }
        this.id = UUID.randomUUID().toString();
        this.accountId = accountId;
        this.cusip = cusip;
        this.securityName = securityName;
        this.assetClass = assetClass;
        this.quantity = quantity;
        this.marketValue = marketValue.setScale(2, RoundingMode.HALF_UP);
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public String getCusip() { return cusip; }
    public String getSecurityName() { return securityName; }
    public AssetClass getAssetClass() { return assetClass; }
    public BigDecimal getQuantity() { return quantity; }
    public BigDecimal getMarketValue() { return marketValue; }
}
