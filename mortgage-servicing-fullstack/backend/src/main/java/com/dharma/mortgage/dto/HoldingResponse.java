package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.AssetClass;
import com.dharma.mortgage.model.SecurityHolding;
import java.math.BigDecimal;

public class HoldingResponse {
    private final String id;
    private final String accountId;
    private final String cusip;
    private final String securityName;
    private final AssetClass assetClass;
    private final BigDecimal quantity;
    private final BigDecimal marketValue;

    public HoldingResponse(SecurityHolding holding) {
        this.id = holding.getId();
        this.accountId = holding.getAccountId();
        this.cusip = holding.getCusip();
        this.securityName = holding.getSecurityName();
        this.assetClass = holding.getAssetClass();
        this.quantity = holding.getQuantity();
        this.marketValue = holding.getMarketValue();
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public String getCusip() { return cusip; }
    public String getSecurityName() { return securityName; }
    public AssetClass getAssetClass() { return assetClass; }
    public BigDecimal getQuantity() { return quantity; }
    public BigDecimal getMarketValue() { return marketValue; }
}
