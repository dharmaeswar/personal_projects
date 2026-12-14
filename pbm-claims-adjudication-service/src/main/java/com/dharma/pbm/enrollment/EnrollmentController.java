package com.dharma.pbm.enrollment;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * REST API for benefits-enrollment elections, behind the same bearer-token
 * gate as the claims API. Member references are masked in every response.
 * POST /api/enrollments — elect a plan (idempotent via X-Idempotency-Key)
 * GET  /api/enrollments/{id} — one election with premium split and events
 * POST /api/enrollments/{id}/cancel?cancelDate= — cancel before effective date
 * GET  /api/enrollment-plans — seeded synthetic plan catalog
 */
@RestController
@RequestMapping("/api")
public class EnrollmentController {
    private final EnrollmentService service;

    public EnrollmentController(EnrollmentService service) {
        this.service = service;
    }

    public record ElectRequest(
            @NotBlank String memberRef,
            @NotBlank String planCode,
            @NotNull BenefitEnrollment.CoverageTier tier,
            @NotNull LocalDate electionDate,
            @NotNull LocalDate effectiveDate) {}

    public record EnrollmentResponse(String id, String memberRefMasked, String planCode,
                                     String tier, String status, String rejectionReason,
                                     BenefitEnrollment.Premium premium, boolean replayed,
                                     List<BenefitEnrollment.EnrollmentEvent> events) {}

    private EnrollmentResponse toResponse(BenefitEnrollment e, boolean replayed) {
        return new EnrollmentResponse(e.getId(), e.maskedMemberRef(), e.getPlanCode(),
                e.getTier().name(), e.getStatus().name(), e.getRejectionReason(),
                e.getPremium(), replayed, e.getEvents());
    }

    @PostMapping("/enrollments")
    public ResponseEntity<EnrollmentResponse> elect(
            @Valid @RequestBody ElectRequest req,
            @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey) {
        EnrollmentService.Election election = service.elect(new EnrollmentService.ElectRequest(
                req.memberRef(), req.planCode(), req.tier(), req.electionDate(),
                req.effectiveDate(), idempotencyKey));
        BenefitEnrollment enrollment = service.find(election.enrollmentId()).orElseThrow();
        HttpStatus status = election.replayed() ? HttpStatus.OK : HttpStatus.CREATED;
        return ResponseEntity.status(status).body(toResponse(enrollment, election.replayed()));
    }

    @GetMapping("/enrollments/{id}")
    public ResponseEntity<EnrollmentResponse> get(@PathVariable String id) {
        return service.find(id)
                .map(e -> ResponseEntity.ok(toResponse(e, false)))
                .orElse(ResponseEntity.notFound().build());
    }

    @PostMapping("/enrollments/{id}/cancel")
    public ResponseEntity<?> cancel(@PathVariable String id,
                                    @RequestParam LocalDate cancelDate) {
        try {
            return ResponseEntity.ok(toResponse(service.cancel(id, cancelDate), false));
        } catch (IllegalArgumentException ex) {
            return ResponseEntity.notFound().build();
        } catch (IllegalStateException ex) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("error", ex.getMessage()));
        }
    }

    @GetMapping("/enrollment-plans")
    public List<EnrollmentService.Plan> plans() {
        return service.plans();
    }
}
