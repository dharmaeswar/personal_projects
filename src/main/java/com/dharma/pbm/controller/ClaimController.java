package com.dharma.pbm.controller;

import com.dharma.pbm.dto.ClaimRequest;
import com.dharma.pbm.dto.ClaimResponse;
import com.dharma.pbm.model.Claim;
import com.dharma.pbm.service.ClaimAdjudicationService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/claims")
public class ClaimController {

    private final ClaimAdjudicationService service;

    public ClaimController(ClaimAdjudicationService service) {
        this.service = service;
    }

    @PostMapping
    public ResponseEntity<ClaimResponse> submitClaim(@Valid @RequestBody ClaimRequest request) {
        Claim claim = service.submitAndAdjudicate(request);
        return ResponseEntity.status(HttpStatus.CREATED).body(new ClaimResponse(claim));
    }

    @GetMapping("/{claimId}")
    public ResponseEntity<ClaimResponse> getClaim(@PathVariable String claimId) {
        return service.findById(claimId)
                .map(c -> ResponseEntity.ok(new ClaimResponse(c)))
                .orElseGet(() -> ResponseEntity.notFound().build());
    }
}
