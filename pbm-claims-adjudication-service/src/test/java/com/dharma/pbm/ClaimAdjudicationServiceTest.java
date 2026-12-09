package com.dharma.pbm;

import com.dharma.pbm.dto.ClaimRequest;
import com.dharma.pbm.events.InMemoryClaimEventPublisher;
import com.dharma.pbm.model.Claim;
import com.dharma.pbm.repository.ClaimRepository;
import com.dharma.pbm.repository.EligibilityRegistry;
import com.dharma.pbm.repository.PricingTable;
import com.dharma.pbm.service.ClaimAdjudicationService;
import com.dharma.pbm.service.DuplicateClaimException;
import java.math.BigDecimal;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ClaimAdjudicationServiceTest {

    private ClaimAdjudicationService service() {
        return new ClaimAdjudicationService(new ClaimRepository(), new EligibilityRegistry(),
                new PricingTable(), new InMemoryClaimEventPublisher());
    }

    private ClaimRequest request(String claimId, String memberId, String ndc,
                                 int quantity, int daysSupply, String amount, LocalDate fillDate) {
        ClaimRequest r = new ClaimRequest();
        r.setClaimId(claimId);
        r.setMemberId(memberId);
        r.setNdc(ndc);
        r.setQuantity(quantity);
        r.setDaysSupply(daysSupply);
        r.setAmount(new BigDecimal(amount));
        r.setFillDate(fillDate);
        return r;
    }

    @Test
    void approvesEligibleClaimWithCorrectAmount() {
        Claim claim = service().submitAndAdjudicate(
                request("C-1", "M1001", "00093005301", 30, 30, "126.00", LocalDate.of(2026, 6, 15)));
        assertEquals(Claim.Status.APPROVED, claim.getStatus());
    }

    @Test
    void deniesMemberNotEligibleOnFillDate() {
        Claim claim = service().submitAndAdjudicate(
                request("C-2", "M1003", "00093005301", 30, 30, "126.00", LocalDate.of(2026, 12, 15)));
        assertEquals(Claim.Status.DENIED, claim.getStatus());
        assertEquals("Member not eligible on fill date", claim.getDecisionReason());
    }

    @Test
    void deniesUnknownMember() {
        Claim claim = service().submitAndAdjudicate(
                request("C-3", "M9999", "00093005301", 30, 30, "126.00", LocalDate.of(2026, 6, 15)));
        assertEquals(Claim.Status.DENIED, claim.getStatus());
    }

    @Test
    void deniesNdcNotInPricingFeed() {
        Claim claim = service().submitAndAdjudicate(
                request("C-4", "M1001", "00000000000", 30, 30, "126.00", LocalDate.of(2026, 6, 15)));
        assertEquals(Claim.Status.DENIED, claim.getStatus());
        assertEquals("NDC not in pricing feed", claim.getDecisionReason());
    }

    @Test
    void deniesAmountMismatch() {
        Claim claim = service().submitAndAdjudicate(
                request("C-5", "M1001", "00093005301", 30, 30, "100.00", LocalDate.of(2026, 6, 15)));
        assertEquals(Claim.Status.DENIED, claim.getStatus());
        assertEquals("Amount does not equal quantity x unit price", claim.getDecisionReason());
    }

    @Test
    void rejectsDuplicateClaimId() {
        ClaimAdjudicationService svc = service();
        ClaimRequest r = request("C-6", "M1001", "00093005301", 30, 30, "126.00", LocalDate.of(2026, 6, 15));
        svc.submitAndAdjudicate(r);
        assertThrows(DuplicateClaimException.class, () -> svc.submitAndAdjudicate(r));
    }

    @Test
    void publishesReceivedAndAdjudicatedEvents() {
        InMemoryClaimEventPublisher publisher = new InMemoryClaimEventPublisher();
        ClaimAdjudicationService svc = new ClaimAdjudicationService(new ClaimRepository(),
                new EligibilityRegistry(), new PricingTable(), publisher);
        svc.submitAndAdjudicate(
                request("C-7", "M1001", "00071015523", 30, 30, "262.50", LocalDate.of(2026, 6, 15)));
        assertEquals(2, publisher.eventsFor("C-7").size());
        assertEquals("pbm.claims.received", publisher.eventsFor("C-7").get(0).getTopic());
        assertEquals("pbm.claims.adjudicated", publisher.eventsFor("C-7").get(1).getTopic());
        assertEquals("APPROVED", publisher.eventsFor("C-7").get(1).getStatus());
    }

    @Test
    void masksMemberIdLeavingLastFour() {
        assertEquals("****1001", ClaimAdjudicationService.maskMemberId("M1001"));
        assertEquals("****", ClaimAdjudicationService.maskMemberId("M1"));
    }

    @Test
    void findByIdReturnsSubmittedClaim() {
        ClaimAdjudicationService svc = service();
        svc.submitAndAdjudicate(
                request("C-8", "M1002", "00093011701", 20, 20, "250.00", LocalDate.of(2026, 6, 15)));
        assertTrue(svc.findById("C-8").isPresent());
        assertTrue(svc.findById("C-999").isEmpty());
    }
}
