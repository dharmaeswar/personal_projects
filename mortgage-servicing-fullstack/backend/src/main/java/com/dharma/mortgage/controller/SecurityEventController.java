package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.RecordSecurityEventRequest;
import com.dharma.mortgage.dto.SecurityEventResponse;
import com.dharma.mortgage.dto.SecurityEventSummaryResponse;
import com.dharma.mortgage.model.SecuritySeverity;
import com.dharma.mortgage.service.SecurityEventService;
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
@RequestMapping("/api/security/events")
public class SecurityEventController {
    private final SecurityEventService service;

    public SecurityEventController(SecurityEventService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public SecurityEventResponse recordEvent(
            @Valid @RequestBody RecordSecurityEventRequest request) {
        return service.recordEvent(request);
    }

    @GetMapping
    public List<SecurityEventResponse> listEvents(
            @RequestParam(required = false) SecuritySeverity severity) {
        if (severity != null) {
            return service.listEventsBySeverity(severity);
        }
        return service.listEvents();
    }

    @GetMapping("/summary")
    public SecurityEventSummaryResponse summary() {
        return service.summary();
    }

    @PostMapping("/{id}/acknowledge")
    public SecurityEventResponse acknowledge(@PathVariable String id) {
        return service.acknowledge(id);
    }
}
