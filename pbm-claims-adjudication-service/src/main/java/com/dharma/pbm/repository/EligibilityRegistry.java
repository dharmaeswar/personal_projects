package com.dharma.pbm.repository;

import java.time.LocalDate;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Seeded member-eligibility registry: member id -&gt; [coverage start, coverage end].
 * Synthetic demo data only. A member is eligible on the fill date when the fill
 * date falls inside their coverage window (inclusive).
 */
@Component
public class EligibilityRegistry {

    private static final Map<String, LocalDate[]> COVERAGE = Map.of(
            "M1001", new LocalDate[]{LocalDate.of(2026, 1, 1), LocalDate.of(2026, 12, 31)},
            "M1002", new LocalDate[]{LocalDate.of(2026, 1, 1), LocalDate.of(2026, 12, 31)},
            "M1003", new LocalDate[]{LocalDate.of(2026, 3, 1), LocalDate.of(2026, 9, 30)}
    );

    public boolean isEligible(String memberId, LocalDate fillDate) {
        LocalDate[] window = COVERAGE.get(memberId);
        if (window == null) {
            return false;
        }
        return !fillDate.isBefore(window[0]) && !fillDate.isAfter(window[1]);
    }
}
