package com.dharma.banking.dto;
import com.dharma.banking.model.InsuranceClaim; import java.math.BigDecimal; import java.util.List;
public record ClaimResponse(String id,String policyId,String memberId,String category,BigDecimal amount,String status,List<String> events){
 public static ClaimResponse of(InsuranceClaim c){return new ClaimResponse(c.getId(),c.getPolicyId(),c.getMemberId(),c.getCategory(),c.getAmount(),c.getStatus().name(),c.getEvents());}}
