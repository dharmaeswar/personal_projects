package com.dharma.pbm;

import com.dharma.pbm.enrollment.BenefitEnrollment;
import com.dharma.pbm.enrollment.EnrollmentService;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class EnrollmentServiceTest {
    private final EnrollmentService service = new EnrollmentService();

    private EnrollmentService.ElectRequest req(String plan, BenefitEnrollment.CoverageTier tier,
                                               LocalDate election, String key) {
        return new EnrollmentService.ElectRequest("MBR-200001", plan, tier,
                election, LocalDate.of(2027, 1, 1), key);
    }

    @Test
    void familyDisabilityPremiumSplitsEmployerShare() {
        var election = service.elect(req("DISABILITY", BenefitEnrollment.CoverageTier.FAMILY,
                LocalDate.of(2026, 11, 15), "enroll-1"));
        BenefitEnrollment e = service.find(election.enrollmentId()).orElseThrow();
        assertEquals(BenefitEnrollment.Status.ELECTED, e.getStatus());
        // 4200c base x 2.6 family = 10920c gross; employer pays 50%.
        assertEquals(10920, e.getPremium().grossMonthlyCents());
        assertEquals(5460, e.getPremium().employerMonthlyCents());
        assertEquals(5460, e.getPremium().employeeMonthlyCents());
        assertEquals("****0001", e.maskedMemberRef());
    }

    @Test
    void electionOutsideWindowIsRejected() {
        var election = service.elect(req("LIFE", BenefitEnrollment.CoverageTier.EMPLOYEE_ONLY,
                LocalDate.of(2026, 12, 5), "enroll-2"));
        BenefitEnrollment e = service.find(election.enrollmentId()).orElseThrow();
        assertEquals(BenefitEnrollment.Status.REJECTED, e.getStatus());
        assertEquals("OUTSIDE_ENROLLMENT_WINDOW", e.getRejectionReason());
    }

    @Test
    void unknownPlanIsRejected() {
        var election = service.elect(req("DENTAL", BenefitEnrollment.CoverageTier.EMPLOYEE_ONLY,
                LocalDate.of(2026, 11, 15), "enroll-3"));
        assertEquals("UNKNOWN_PLAN",
                service.find(election.enrollmentId()).orElseThrow().getRejectionReason());
    }

    @Test
    void idempotentReplayReturnsOriginalElection() {
        var first = service.elect(req("ACCIDENT", BenefitEnrollment.CoverageTier.EMPLOYEE_SPOUSE,
                LocalDate.of(2026, 11, 10), "enroll-4"));
        var replay = service.elect(req("ACCIDENT", BenefitEnrollment.CoverageTier.EMPLOYEE_SPOUSE,
                LocalDate.of(2026, 11, 10), "enroll-4"));
        assertTrue(replay.replayed());
        assertEquals(first.enrollmentId(), replay.enrollmentId());
        assertEquals(1, service.findByMember("MBR-200001").size());
    }

    @Test
    void cancelBeforeEffectiveDateWorksAndAfterFails() {
        var election = service.elect(req("CRITICAL_ILLNESS",
                BenefitEnrollment.CoverageTier.EMPLOYEE_ONLY, LocalDate.of(2026, 11, 20), "enroll-5"));
        assertThrows(IllegalStateException.class,
                () -> service.cancel(election.enrollmentId(), LocalDate.of(2027, 1, 1)));
        BenefitEnrollment cancelled = service.cancel(election.enrollmentId(), LocalDate.of(2026, 12, 15));
        assertEquals(BenefitEnrollment.Status.CANCELLED, cancelled.getStatus());
        assertEquals(2, cancelled.getEvents().size());
    }
}
