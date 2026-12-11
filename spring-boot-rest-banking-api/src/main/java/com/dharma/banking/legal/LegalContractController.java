package com.dharma.banking.legal;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/legal-contracts")
public class LegalContractController {
    private final LegalContractService service;

    public LegalContractController(LegalContractService service) {
        this.service = service;
    }

    public static class AdvanceContractRequest {
        @NotBlank(message = "toStatus is required")
        private String toStatus;

        public String getToStatus() { return toStatus; }
        public void setToStatus(String toStatus) { this.toStatus = toStatus; }
    }

    @PostMapping
    public LegalContractResponse create(@Valid @RequestBody CreateLegalContractRequest request) {
        return service.createContract(request);
    }

    @GetMapping("/{id}")
    public LegalContractResponse get(@PathVariable String id) {
        return service.getContract(id);
    }

    @GetMapping
    public List<LegalContractResponse> list(@RequestParam(required = false) String status) {
        return service.listContracts(status);
    }

    @PostMapping("/{id}/advance")
    public LegalContractResponse advance(@PathVariable String id,
                                         @Valid @RequestBody AdvanceContractRequest request) {
        LegalContract.Status target;
        try {
            target = LegalContract.Status.valueOf(request.getToStatus().trim().toUpperCase());
        } catch (IllegalArgumentException ex) {
            throw new IllegalArgumentException("Unknown contract status: " + request.getToStatus());
        }
        return service.advanceContract(id, target);
    }

    /** Contract intelligence search across clause headings and text. */
    @GetMapping("/search")
    public List<LegalContractService.ClauseHit> search(
            @RequestParam String q,
            @RequestParam(defaultValue = "10") int limit) {
        return service.searchClauses(q, limit);
    }

    /** Missing-required-clause anomaly report for one contract. */
    @GetMapping("/{id}/anomalies")
    public LegalContractService.AnomalyReport anomalies(@PathVariable String id) {
        return service.anomaliesFor(id);
    }

    @GetMapping("/{id}/events")
    public List<LegalContract.Event> events(@PathVariable String id) {
        return service.eventsFor(id);
    }
}
