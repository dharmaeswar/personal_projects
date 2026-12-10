package com.dharma.pbm.qa;

import com.dharma.pbm.model.Claim;
import com.dharma.pbm.repository.EligibilityRegistry;
import com.dharma.pbm.repository.PricingTable;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Database-testing / data-quality checks over a batch of claim records, of the
 * kind normally written as SQL validation queries against a claims table:
 * duplicate keys, orphan pricing/eligibility references, amount mismatches and
 * out-of-range fields. Each defect names the claim id and the root-cause rule,
 * never the member id (HIPAA-safe reporting).
 */
public class ClaimDataQualityChecker {

    public record Defect(String claimId, String rule, String detail) {
    }

    private final PricingTable pricing;
    private final EligibilityRegistry eligibility;

    public ClaimDataQualityChecker(PricingTable pricing, EligibilityRegistry eligibility) {
        this.pricing = pricing;
        this.eligibility = eligibility;
    }

    public List<Defect> check(List<Claim> claims) {
        List<Defect> defects = new ArrayList<>();
        Set<String> seenIds = new HashSet<>();
        for (Claim claim : claims) {
            if (!seenIds.add(claim.getClaimId())) {
                defects.add(new Defect(claim.getClaimId(), "DUPLICATE_CLAIM_ID",
                        "claim id appears more than once in the batch"));
            }
            if (claim.getQuantity() < 1) {
                defects.add(new Defect(claim.getClaimId(), "QUANTITY_OUT_OF_RANGE",
                        "quantity " + claim.getQuantity() + " is below 1"));
            }
            if (claim.getDaysSupply() < 1 || claim.getDaysSupply() > 90) {
                defects.add(new Defect(claim.getClaimId(), "DAYS_SUPPLY_OUT_OF_RANGE",
                        "days supply " + claim.getDaysSupply() + " is outside 1-90"));
            }
            var unitPrice = pricing.unitPriceFor(claim.getNdc());
            if (unitPrice.isEmpty()) {
                defects.add(new Defect(claim.getClaimId(), "ORPHAN_NDC",
                        "ndc " + claim.getNdc() + " has no pricing-feed row"));
            } else if (claim.getQuantity() >= 1) {
                BigDecimal expected = unitPrice.get()
                        .multiply(BigDecimal.valueOf(claim.getQuantity()))
                        .setScale(2, RoundingMode.HALF_UP);
                if (expected.compareTo(claim.getAmount().setScale(2, RoundingMode.HALF_UP)) != 0) {
                    defects.add(new Defect(claim.getClaimId(), "AMOUNT_MISMATCH",
                            "amount " + claim.getAmount() + " != quantity x unit price " + expected));
                }
            }
            if (!eligibility.isEligible(claim.getMemberId(), claim.getFillDate())) {
                defects.add(new Defect(claim.getClaimId(), "MEMBER_NOT_ELIGIBLE_ON_FILL_DATE",
                        "no coverage window covers fill date " + claim.getFillDate()));
            }
        }
        return defects;
    }
}
