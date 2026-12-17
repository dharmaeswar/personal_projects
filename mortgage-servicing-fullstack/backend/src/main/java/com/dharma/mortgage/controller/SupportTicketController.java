package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.CreateSupportTicketRequest;
import com.dharma.mortgage.dto.SupportTicketResponse;
import com.dharma.mortgage.dto.SupportTicketSummaryResponse;
import com.dharma.mortgage.model.TicketStatus;
import com.dharma.mortgage.service.SupportTicketService;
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
@RequestMapping("/api/support/tickets")
public class SupportTicketController {
    private final SupportTicketService service;

    public SupportTicketController(SupportTicketService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public SupportTicketResponse create(@Valid @RequestBody CreateSupportTicketRequest request) {
        return service.create(request);
    }

    @GetMapping
    public List<SupportTicketResponse> list(@RequestParam(required = false) TicketStatus status) {
        return service.list(status);
    }

    @GetMapping("/summary")
    public SupportTicketSummaryResponse summary() {
        return service.summary();
    }

    @PostMapping("/{id}/start")
    public SupportTicketResponse start(@PathVariable String id) {
        return service.transition(id, "start");
    }

    @PostMapping("/{id}/resolve")
    public SupportTicketResponse resolve(@PathVariable String id) {
        return service.transition(id, "resolve");
    }

    @PostMapping("/{id}/cancel")
    public SupportTicketResponse cancel(@PathVariable String id) {
        return service.transition(id, "cancel");
    }
}
