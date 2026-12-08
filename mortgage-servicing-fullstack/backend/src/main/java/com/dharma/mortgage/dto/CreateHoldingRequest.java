package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.AssetClass;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

public class CreateHoldingRequest {
    @NotBlank(message = "accountId is required")
    private String accountId;

    @NotBlank(message = "cusip is required")
    @Size(min = 9, max = 9, message = "cusip must be exactly 9 characters")
    private String cusip;

    @NotBlank(message = "securityName is required")
    private String securityName;

    @NotNull(message = "assetClass is required")
    private AssetClass assetClass;

    @NotNull(message = "quantity is required")
    @DecimalMin(value = "0.000001", message = "quantity must be positive")
    private BigDecimal quantity;

    @NotNull(message = "marketValue is required")
    @DecimalMin(value = "0.00", message = "marketValue cannot be negative")
    private BigDecimal marketValue;

    public String getAccountId() { return accountId; }
    public void setAccountId(String accountId) { this.accountId = accountId; }
    public String getCusip() { return cusip; }
    public void setCusip(String cusip) { this.cusip = cusip; }
    public String getSecurityName() { return securityName; }
    public void setSecurityName(String securityName) { this.securityName = securityName; }
    public AssetClass getAssetClass() { return assetClass; }
    public void setAssetClass(AssetClass assetClass) { this.assetClass = assetClass; }
    public BigDecimal getQuantity() { return quantity; }
    public void setQuantity(BigDecimal quantity) { this.quantity = quantity; }
    public BigDecimal getMarketValue() { return marketValue; }
    public void setMarketValue(BigDecimal marketValue) { this.marketValue = marketValue; }
}
