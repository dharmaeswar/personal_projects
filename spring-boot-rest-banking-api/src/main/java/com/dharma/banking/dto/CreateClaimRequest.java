package com.dharma.banking.dto;
import jakarta.validation.constraints.*; import java.math.BigDecimal;
public class CreateClaimRequest{@NotBlank private String policyId;@NotBlank private String memberId;@NotBlank private String category;@NotNull @DecimalMin("0.01") private BigDecimal amount;
 public String getPolicyId(){return policyId;} public void setPolicyId(String v){policyId=v;}
 public String getMemberId(){return memberId;} public void setMemberId(String v){memberId=v;}
 public String getCategory(){return category;} public void setCategory(String v){category=v;}
 public BigDecimal getAmount(){return amount;} public void setAmount(BigDecimal v){amount=v;}}
