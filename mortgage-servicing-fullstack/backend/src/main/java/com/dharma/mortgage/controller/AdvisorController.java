package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.AdvisorBookSummaryResponse;
import com.dharma.mortgage.dto.AdvisorClientResponse;
import com.dharma.mortgage.dto.CreateAdvisorClientRequest;
import com.dharma.mortgage.dto.RecordReviewRequest;
import com.dharma.mortgage.service.AdvisorService;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/advisor")
public class AdvisorController {
    private final AdvisorService service;

    public AdvisorController(AdvisorService service) {
        this.service = service;
    }

    @PostMapping("/clients")
    @ResponseStatus(HttpStatus.CREATED)
    public AdvisorClientResponse createClient(
            @Valid @RequestBody CreateAdvisorClientRequest request) {
        return service.createClient(request);
    }

    @GetMapping("/clients")
    public List<AdvisorClientResponse> listClients(
            @RequestParam(required = false) String advisorId) {
        return service.listClients(advisorId);
    }

    @GetMapping("/clients/{id}")
    public AdvisorClientResponse getClient(@PathVariable String id) {
        return service.getClient(id);
    }

    @PostMapping("/clients/{id}/review")
    public AdvisorClientResponse recordReview(@PathVariable String id,
            @Valid @RequestBody RecordReviewRequest request) {
        return service.recordReview(id, request);
    }

    @GetMapping("/book/summary")
    public AdvisorBookSummaryResponse bookSummary(
            @RequestParam(required = false) String advisorId) {
        return service.bookSummary(advisorId);
    }
}
