package com.dharma.banking;
import com.dharma.banking.dto.*; import com.dharma.banking.service.ClaimService; import java.math.BigDecimal; import org.junit.jupiter.api.Test; import static org.junit.jupiter.api.Assertions.*;
class ClaimServiceTest{
 CreateClaimRequest req(){CreateClaimRequest r=new CreateClaimRequest();r.setPolicyId("P1");r.setMemberId("M1");r.setCategory("ACCIDENT");r.setAmount(new BigDecimal("500.00"));return r;}
 @Test void lifecycleAndIdempotency(){ClaimService s=new ClaimService();var c=s.create(req(),"k1");assertEquals(c.id(),s.create(req(),"k1").id());
  assertEquals("IN_REVIEW",s.advance(c.id(),"IN_REVIEW").status());assertEquals("APPROVED",s.advance(c.id(),"APPROVED").status());
  assertEquals("PAID",s.advance(c.id(),"PAID").status());assertEquals(1,s.list("M1").size());}
 @Test void invalidTransitionRejected(){ClaimService s=new ClaimService();var c=s.create(req(),null);
  assertThrows(IllegalStateException.class,()->s.advance(c.id(),"PAID"));}}
