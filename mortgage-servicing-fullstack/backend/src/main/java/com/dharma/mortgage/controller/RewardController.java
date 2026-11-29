package com.dharma.mortgage.controller;

import com.dharma.mortgage.dto.CreateRewardAccountRequest;
import com.dharma.mortgage.dto.EarnPointsRequest;
import com.dharma.mortgage.dto.RedeemPointsRequest;
import com.dharma.mortgage.dto.RewardAccountResponse;
import com.dharma.mortgage.dto.RewardSummaryResponse;
import com.dharma.mortgage.service.RewardService;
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
@RequestMapping("/api/rewards")
public class RewardController {
    private final RewardService service;

    public RewardController(RewardService service) {
        this.service = service;
    }

    @PostMapping("/accounts")
    @ResponseStatus(HttpStatus.CREATED)
    public RewardAccountResponse createAccount(
            @Valid @RequestBody CreateRewardAccountRequest request) {
        return service.createAccount(request);
    }

    @GetMapping("/accounts")
    public List<RewardAccountResponse> listAccounts() {
        return service.listAccounts();
    }

    @GetMapping("/summary")
    public RewardSummaryResponse summary() {
        return service.summary();
    }

    @GetMapping("/accounts/{id}")
    public RewardAccountResponse getAccount(@PathVariable String id) {
        return service.getAccount(id);
    }

    @PostMapping("/accounts/{id}/earn")
    public RewardAccountResponse earn(@PathVariable String id,
            @Valid @RequestBody EarnPointsRequest request) {
        return service.earnPoints(id, request);
    }

    @PostMapping("/accounts/{id}/redeem")
    public RewardAccountResponse redeem(@PathVariable String id,
            @Valid @RequestBody RedeemPointsRequest request) {
        return service.redeemPoints(id, request);
    }
}
