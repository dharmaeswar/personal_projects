package com.dharma.pbm.enrollment;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/**
 * A workplace-benefits enrollment election (disability, life, accident,
 * critical illness) of the kind a benefits-enrollment platform records.
 * All data is synthetic demo data; member references are opaque and masked.
 */
public class BenefitEnrollment {
    public enum Status { ELECTED, REJECTED, CANCELLED }
    public enum CoverageTier { EMPLOYEE_ONLY, EMPLOYEE_SPOUSE, FAMILY }

    private final String id;
    private final String memberRef;
    private final String planCode;
    private final CoverageTier tier;
    private final LocalDate electionDate;
    private final LocalDate effectiveDate;
    private final String idempotencyKey;
    private Status status = Status.ELECTED;
    private String rejectionReason;
    private Premium premium;
    private final List<EnrollmentEvent> events = new ArrayList<>();

    public BenefitEnrollment(String id, String memberRef, String planCode, CoverageTier tier,
                             LocalDate electionDate, LocalDate effectiveDate, String idempotencyKey) {
        this.id = id;
        this.memberRef = memberRef;
        this.planCode = planCode;
        this.tier = tier;
        this.electionDate = electionDate;
        this.effectiveDate = effectiveDate;
        this.idempotencyKey = idempotencyKey;
    }

    public String getId() { return id; }
    public String getMemberRef() { return memberRef; }
    public String getPlanCode() { return planCode; }
    public CoverageTier getTier() { return tier; }
    public LocalDate getElectionDate() { return electionDate; }
    public LocalDate getEffectiveDate() { return effectiveDate; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public Status getStatus() { return status; }
    public void setStatus(Status status) { this.status = status; }
    public String getRejectionReason() { return rejectionReason; }
    public void setRejectionReason(String rejectionReason) { this.rejectionReason = rejectionReason; }
    public Premium getPremium() { return premium; }
    public void setPremium(Premium premium) { this.premium = premium; }
    public List<EnrollmentEvent> getEvents() { return List.copyOf(events); }
    public void addEvent(EnrollmentEvent event) { events.add(event); }

    public String maskedMemberRef() {
        if (memberRef == null || memberRef.length() <= 4) return "****";
        return "****" + memberRef.substring(memberRef.length() - 4);
    }

    /** Monthly premium split in cents: gross, employer contribution, employee cost. */
    public record Premium(long grossMonthlyCents, long employerMonthlyCents,
                          long employeeMonthlyCents, int employerPercent) {}

    /** Append-only enrollment event, one row per state transition. */
    public record EnrollmentEvent(String type, String enrollmentId, String detail, Instant at) {}
}
