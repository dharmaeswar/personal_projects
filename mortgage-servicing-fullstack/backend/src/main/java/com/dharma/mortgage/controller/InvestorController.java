package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.CreateDecisionRequest;
import com.dharma.mortgage.dto.InvestorDecisionResponse;
import com.dharma.mortgage.dto.InvestorPoolResponse;
import com.dharma.mortgage.service.InvestorService;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/investor")
public class InvestorController {
    private final InvestorService service;

    public InvestorController(InvestorService service) {
        this.service = service;
    }

    @GetMapping("/pools")
    public List<InvestorPoolResponse> pools() {
        return service.listPools();
    }

    @GetMapping("/pools/{poolId}")
    public InvestorPoolResponse pool(@PathVariable String poolId) {
        return service.getPool(poolId);
    }

    @PostMapping("/pools/{poolId}/decisions")
    @ResponseStatus(HttpStatus.CREATED)
    public InvestorDecisionResponse decide(@PathVariable String poolId,
                                           @Valid @RequestBody CreateDecisionRequest request) {
        return service.recordDecision(poolId, request);
    }

    @GetMapping("/decisions")
    public List<InvestorDecisionResponse> decisions() {
        return service.listDecisions();
    }
}
