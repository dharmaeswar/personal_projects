package com.dharma.pbm;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.pbm.model.Claim;
import com.dharma.pbm.qa.ClaimDataQualityChecker;
import com.dharma.pbm.repository.EligibilityRegistry;
import com.dharma.pbm.repository.PricingTable;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;

class ClaimDataQualityCheckerTest {

    private final ClaimDataQualityChecker checker =
            new ClaimDataQualityChecker(new PricingTable(), new EligibilityRegistry());

    private Claim claim(String id, String member, String ndc, int qty, int days, String amount) {
        return new Claim(id, member, ndc, qty, days, new BigDecimal(amount), LocalDate.of(2026, 6, 15));
    }

    @Test
    void cleanBatchHasNoDefects() {
        var defects = checker.check(List.of(
                claim("C-1", "M1001", "00093005301", 30, 30, "126.00"),
                claim("C-2", "M1002", "00071015523", 10, 30, "87.50")));
        assertTrue(defects.isEmpty());
    }

    @Test
    void duplicateClaimIdIsFlaggedOnce() {
        var defects = checker.check(List.of(
                claim("C-1", "M1001", "00093005301", 30, 30, "126.00"),
                claim("C-1", "M1001", "00093005301", 30, 30, "126.00")));
        assertEquals(1, defects.size());
        assertEquals("DUPLICATE_CLAIM_ID", defects.get(0).rule());
    }

    @Test
    void orphanNdcAndAmountMismatchAreRootCaused() {
        var defects = checker.check(List.of(
                claim("C-3", "M1001", "99999999999", 30, 30, "126.00"),
                claim("C-4", "M1001", "00093005301", 30, 30, "999.99")));
        assertEquals(List.of("ORPHAN_NDC", "AMOUNT_MISMATCH"),
                defects.stream().map(ClaimDataQualityChecker.Defect::rule).toList());
    }

    @Test
    void outOfRangeAndIneligibleAreFlaggedWithoutMemberId() {
        var defects = checker.check(List.of(
                claim("C-5", "M9999", "00093005301", 0, 120, "0.00")));
        var rules = defects.stream().map(ClaimDataQualityChecker.Defect::rule).toList();
        assertTrue(rules.contains("QUANTITY_OUT_OF_RANGE"));
        assertTrue(rules.contains("DAYS_SUPPLY_OUT_OF_RANGE"));
        assertTrue(rules.contains("MEMBER_NOT_ELIGIBLE_ON_FILL_DATE"));
        assertTrue(defects.stream().noneMatch(d -> d.detail().contains("M9999")));
    }
}
