package com.dharma.pbm.service;

import com.dharma.pbm.dto.ClaimRequest;
import com.dharma.pbm.events.ClaimEventPublisher;
import com.dharma.pbm.model.Claim;
import com.dharma.pbm.repository.ClaimRepository;
import com.dharma.pbm.repository.EligibilityRegistry;
import com.dharma.pbm.repository.PricingTable;
import java.math.BigDecimal;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class ClaimAdjudicationService {

    private static final Logger log = LoggerFactory.getLogger(ClaimAdjudicationService.class);

    private final ClaimRepository repository;
    private final EligibilityRegistry eligibility;
    private final PricingTable pricing;
    private final ClaimEventPublisher events;

    public ClaimAdjudicationService(ClaimRepository repository, EligibilityRegistry eligibility,
                                    PricingTable pricing, ClaimEventPublisher events) {
        this.repository = repository;
        this.eligibility = eligibility;
        this.pricing = pricing;
        this.events = events;
    }

    /** Submits a claim and adjudicates it in one step. Throws DuplicateClaimException on a repeat id. */
    public Claim submitAndAdjudicate(ClaimRequest request) {
        Claim claim = new Claim(request.getClaimId(), request.getMemberId(), request.getNdc(),
                request.getQuantity(), request.getDaysSupply(), request.getAmount(), request.getFillDate());
        if (!repository.saveIfAbsent(claim)) {
            throw new DuplicateClaimException(request.getClaimId());
        }
        events.publishReceived(claim.getClaimId());
        adjudicate(claim);
        events.publishAdjudicated(claim.getClaimId(), claim.getStatus().name());
        // HIPAA: logs carry the claim id and decision only — never the member id or PHI.
        log.info("Claim {} adjudicated: {} ({})", claim.getClaimId(),
                claim.getStatus(), claim.getDecisionReason());
        return claim;
    }

    /** Applies the PBM rules in order; the first failing rule decides the denial reason. */
    public void adjudicate(Claim claim) {
        String denial = firstFailingRule(claim);
        if (denial == null) {
            claim.setStatus(Claim.Status.APPROVED);
            claim.setDecisionReason("All adjudication rules passed");
        } else {
            claim.setStatus(Claim.Status.DENIED);
            claim.setDecisionReason(denial);
        }
    }

    private String firstFailingRule(Claim claim) {
        if (!eligibility.isEligible(claim.getMemberId(), claim.getFillDate())) {
            return "Member not eligible on fill date";
        }
        Optional<BigDecimal> unitPrice = pricing.unitPriceFor(claim.getNdc());
        if (unitPrice.isEmpty()) {
            return "NDC not in pricing feed";
        }
        BigDecimal expected = unitPrice.get().multiply(BigDecimal.valueOf(claim.getQuantity()));
        if (expected.compareTo(claim.getAmount()) != 0) {
            return "Amount does not equal quantity x unit price";
        }
        if (claim.getQuantity() < 1 || claim.getDaysSupply() < 1 || claim.getDaysSupply() > 90) {
            return "Quantity or days supply out of bounds";
        }
        return null;
    }

    public Optional<Claim> findById(String claimId) {
        return repository.findById(claimId);
    }

    /** Masks a member id for any place it must appear in output: only the last 4 chars show. */
    public static String maskMemberId(String memberId) {
        if (memberId == null || memberId.length() <= 4) {
            return "****";
        }
        return "****" + memberId.substring(memberId.length() - 4);
    }
}
