package com.dharma.pbm.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Digits;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import java.math.BigDecimal;
import java.time.LocalDate;

public class ClaimRequest {

    @NotBlank
    private String claimId;

    @NotBlank
    private String memberId;

    @NotBlank
    @Pattern(regexp = "\\d{11}", message = "NDC must be exactly 11 digits")
    private String ndc;

    @Min(1)
    private int quantity;

    @Min(1)
    @Max(90)
    private int daysSupply;

    @NotNull
    @DecimalMin(value = "0.01")
    @Digits(integer = 10, fraction = 2)
    private BigDecimal amount;

    @NotNull
    private LocalDate fillDate;

    public String getClaimId() { return claimId; }
    public void setClaimId(String claimId) { this.claimId = claimId; }
    public String getMemberId() { return memberId; }
    public void setMemberId(String memberId) { this.memberId = memberId; }
    public String getNdc() { return ndc; }
    public void setNdc(String ndc) { this.ndc = ndc; }
    public int getQuantity() { return quantity; }
    public void setQuantity(int quantity) { this.quantity = quantity; }
    public int getDaysSupply() { return daysSupply; }
    public void setDaysSupply(int daysSupply) { this.daysSupply = daysSupply; }
    public BigDecimal getAmount() { return amount; }
    public void setAmount(BigDecimal amount) { this.amount = amount; }
    public LocalDate getFillDate() { return fillDate; }
    public void setFillDate(LocalDate fillDate) { this.fillDate = fillDate; }
}
