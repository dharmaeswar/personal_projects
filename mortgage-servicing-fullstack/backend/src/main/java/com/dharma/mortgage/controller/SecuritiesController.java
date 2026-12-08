package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.CorporateActionResponse;
import com.dharma.mortgage.dto.CreateCorporateActionRequest;
import com.dharma.mortgage.dto.CreateHoldingRequest;
import com.dharma.mortgage.dto.CreateSettlementRequest;
import com.dharma.mortgage.dto.FailSettlementRequest;
import com.dharma.mortgage.dto.HoldingResponse;
import com.dharma.mortgage.dto.HoldingsSummaryResponse;
import com.dharma.mortgage.dto.SettlementResponse;
import com.dharma.mortgage.service.SecuritiesService;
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
@RequestMapping("/api/securities")
public class SecuritiesController {
    private final SecuritiesService service;

    public SecuritiesController(SecuritiesService service) {
        this.service = service;
    }

    @PostMapping("/holdings")
    @ResponseStatus(HttpStatus.CREATED)
    public HoldingResponse createHolding(
            @Valid @RequestBody CreateHoldingRequest request) {
        return service.createHolding(request);
    }

    @GetMapping("/holdings")
    public List<HoldingResponse> listHoldings(
            @RequestParam(required = false) String accountId) {
        return service.listHoldings(accountId);
    }

    @GetMapping("/holdings/{id}")
    public HoldingResponse getHolding(@PathVariable String id) {
        return service.getHolding(id);
    }

    @GetMapping("/holdings/summary")
    public HoldingsSummaryResponse holdingsSummary(
            @RequestParam(required = false) String accountId) {
        return service.holdingsSummary(accountId);
    }

    @PostMapping("/corporate-actions")
    @ResponseStatus(HttpStatus.CREATED)
    public CorporateActionResponse createCorporateAction(
            @Valid @RequestBody CreateCorporateActionRequest request) {
        return service.createCorporateAction(request);
    }

    @GetMapping("/corporate-actions")
    public List<CorporateActionResponse> listCorporateActions(
            @RequestParam(required = false) String cusip) {
        return service.listCorporateActions(cusip);
    }

    @PostMapping("/corporate-actions/{id}/open-election")
    public CorporateActionResponse openElection(@PathVariable String id) {
        return service.openElection(id);
    }

    @PostMapping("/corporate-actions/{id}/process")
    public CorporateActionResponse processAction(@PathVariable String id) {
        return service.processAction(id);
    }

    @PostMapping("/settlements")
    @ResponseStatus(HttpStatus.CREATED)
    public SettlementResponse createSettlement(
            @Valid @RequestBody CreateSettlementRequest request) {
        return service.createSettlement(request);
    }

    @GetMapping("/settlements")
    public List<SettlementResponse> listSettlements(
            @RequestParam(required = false) String holdingId) {
        return service.listSettlements(holdingId);
    }

    @PostMapping("/settlements/{id}/settle")
    public SettlementResponse settle(@PathVariable String id) {
        return service.settle(id);
    }

    @PostMapping("/settlements/{id}/fail")
    public SettlementResponse failSettlement(@PathVariable String id,
            @Valid @RequestBody FailSettlementRequest request) {
        return service.failSettlement(id, request);
    }
}
