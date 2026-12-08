package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.RiskProfile;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

public class CreateAdvisorClientRequest {
    @NotBlank(message = "advisorId is required")
    private String advisorId;

    @NotBlank(message = "clientName is required")
    private String clientName;

    @NotBlank(message = "email is required")
    @Email(message = "email must be a valid email address")
    private String email;

    @NotNull(message = "riskProfile is required")
    private RiskProfile riskProfile;

    @NotNull(message = "totalAssets is required")
    @DecimalMin(value = "0.00", message = "totalAssets cannot be negative")
    private BigDecimal totalAssets;

    @Min(value = 0, message = "accountCount cannot be negative")
    private int accountCount;

    public String getAdvisorId() { return advisorId; }
    public void setAdvisorId(String advisorId) { this.advisorId = advisorId; }
    public String getClientName() { return clientName; }
    public void setClientName(String clientName) { this.clientName = clientName; }
    public String getEmail() { return email; }
    public void setEmail(String email) { this.email = email; }
    public RiskProfile getRiskProfile() { return riskProfile; }
    public void setRiskProfile(RiskProfile riskProfile) { this.riskProfile = riskProfile; }
    public BigDecimal getTotalAssets() { return totalAssets; }
    public void setTotalAssets(BigDecimal totalAssets) { this.totalAssets = totalAssets; }
    public int getAccountCount() { return accountCount; }
    public void setAccountCount(int accountCount) { this.accountCount = accountCount; }
}
