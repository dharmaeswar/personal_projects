package com.dharma.pbm.enrollment;

import org.springframework.stereotype.Service;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Benefits-enrollment elections: open-enrollment window check, plan catalog
 * lookup, tier-priced monthly premium with an employer contribution split,
 * idempotent submission, and cancel-before-effective-date. The store is
 * in-memory and mirrors a relational enrollment table's lookup shape; no
 * real insurer system or member data is involved.
 */
@Service
public class EnrollmentService {

    /** Seeded synthetic plan catalog: base employee-only monthly premium in cents. */
    public record Plan(String planCode, String name, long baseMonthlyCents, int employerPercent) {}

    private static final Map<String, Plan> PLANS = Map.of(
            "DISABILITY", new Plan("DISABILITY", "Short-Term Disability", 4200, 50),
            "LIFE", new Plan("LIFE", "Term Life", 1850, 100),
            "ACCIDENT", new Plan("ACCIDENT", "Accident Insurance", 1295, 0),
            "CRITICAL_ILLNESS", new Plan("CRITICAL_ILLNESS", "Critical Illness", 2600, 25));

    /** Tier multipliers in basis points of the employee-only base premium. */
    private static final Map<BenefitEnrollment.CoverageTier, Integer> TIER_BPS = Map.of(
            BenefitEnrollment.CoverageTier.EMPLOYEE_ONLY, 10_000,
            BenefitEnrollment.CoverageTier.EMPLOYEE_SPOUSE, 18_000,
            BenefitEnrollment.CoverageTier.FAMILY, 26_000);

    public static final LocalDate WINDOW_START = LocalDate.of(2026, 11, 1);
    public static final LocalDate WINDOW_END = LocalDate.of(2026, 11, 30);

    private final Map<String, BenefitEnrollment> byId = new ConcurrentHashMap<>();
    private final Map<String, String> idByIdempotencyKey = new ConcurrentHashMap<>();

    public record ElectRequest(String memberRef, String planCode,
                               BenefitEnrollment.CoverageTier tier,
                               LocalDate electionDate, LocalDate effectiveDate,
                               String idempotencyKey) {}

    public record Election(String enrollmentId, boolean replayed) {}

    public List<Plan> plans() {
        return PLANS.values().stream().sorted(java.util.Comparator.comparing(Plan::planCode)).toList();
    }

    public Election elect(ElectRequest req) {
        if (req.idempotencyKey() != null) {
            String existing = idByIdempotencyKey.get(req.idempotencyKey());
            if (existing != null) return new Election(existing, true);
        }
        BenefitEnrollment enrollment = new BenefitEnrollment(
                UUID.randomUUID().toString(), req.memberRef(), req.planCode(), req.tier(),
                req.electionDate(), req.effectiveDate(), req.idempotencyKey());
        Plan plan = PLANS.get(req.planCode());
        if (plan == null) {
            reject(enrollment, "UNKNOWN_PLAN");
        } else if (req.electionDate().isBefore(WINDOW_START) || req.electionDate().isAfter(WINDOW_END)) {
            reject(enrollment, "OUTSIDE_ENROLLMENT_WINDOW");
        } else if (!req.effectiveDate().isAfter(req.electionDate())) {
            reject(enrollment, "EFFECTIVE_DATE_NOT_AFTER_ELECTION");
        } else {
            long gross = Math.round(plan.baseMonthlyCents() * TIER_BPS.get(req.tier()) / 10_000.0);
            long employer = Math.round(gross * plan.employerPercent() / 100.0);
            enrollment.setPremium(new BenefitEnrollment.Premium(
                    gross, employer, gross - employer, plan.employerPercent()));
            enrollment.addEvent(new BenefitEnrollment.EnrollmentEvent(
                    "ELECTED", enrollment.getId(),
                    plan.planCode() + " " + req.tier() + " employeeMonthlyCents="
                            + (gross - employer), Instant.now()));
        }
        byId.put(enrollment.getId(), enrollment);
        if (req.idempotencyKey() != null) {
            idByIdempotencyKey.put(req.idempotencyKey(), enrollment.getId());
        }
        return new Election(enrollment.getId(), false);
    }

    private void reject(BenefitEnrollment enrollment, String reason) {
        enrollment.setStatus(BenefitEnrollment.Status.REJECTED);
        enrollment.setRejectionReason(reason);
        enrollment.addEvent(new BenefitEnrollment.EnrollmentEvent(
                "REJECTED", enrollment.getId(), reason, Instant.now()));
    }

    /** Cancel is allowed only for an elected enrollment before its effective date. */
    public BenefitEnrollment cancel(String id, LocalDate cancelDate) {
        BenefitEnrollment enrollment = byId.get(id);
        if (enrollment == null) throw new IllegalArgumentException("unknown enrollment " + id);
        if (enrollment.getStatus() != BenefitEnrollment.Status.ELECTED) {
            throw new IllegalStateException("only ELECTED enrollments can be cancelled");
        }
        if (!cancelDate.isBefore(enrollment.getEffectiveDate())) {
            throw new IllegalStateException("cannot cancel on or after the effective date");
        }
        enrollment.setStatus(BenefitEnrollment.Status.CANCELLED);
        enrollment.addEvent(new BenefitEnrollment.EnrollmentEvent(
                "CANCELLED", id, "cancelled " + cancelDate, Instant.now()));
        return enrollment;
    }

    public Optional<BenefitEnrollment> find(String id) {
        return Optional.ofNullable(byId.get(id));
    }

    public List<BenefitEnrollment> findByMember(String memberRef) {
        return byId.values().stream()
                .filter(e -> e.getMemberRef().equals(memberRef))
                .toList();
    }
}
