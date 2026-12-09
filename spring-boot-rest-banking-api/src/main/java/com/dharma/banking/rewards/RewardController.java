package com.dharma.banking.rewards;

import com.dharma.banking.dto.BatchAccrualReport;
import com.dharma.banking.dto.BatchAccrualRequest;
import com.dharma.banking.dto.CreateRewardAccountRequest;
import com.dharma.banking.dto.RewardAccountResponse;
import com.dharma.banking.dto.RewardActivityResponse;
import com.dharma.banking.dto.RewardPointsRequest;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/rewards")
public class RewardController {
    private final RewardService service;

    public RewardController(RewardService service) {
        this.service = service;
    }

    @PostMapping("/accounts")
    public RewardAccountResponse createAccount(
            @Valid @RequestBody CreateRewardAccountRequest request) {
        return service.createAccount(request.getAdvisorReference());
    }

    @GetMapping("/accounts/{id}")
    public RewardAccountResponse getAccount(@PathVariable String id) {
        return service.getAccount(id);
    }

    @PostMapping("/accounts/{id}/earn")
    public RewardActivityResponse earn(@PathVariable String id,
                                       @Valid @RequestBody RewardPointsRequest request) {
        return service.earn(id, request);
    }

    @PostMapping("/accounts/{id}/redeem")
    public RewardActivityResponse redeem(@PathVariable String id,
                                         @Valid @RequestBody RewardPointsRequest request) {
        return service.redeem(id, request);
    }

    @GetMapping("/accounts/{id}/activities")
    public List<RewardActivityResponse> activities(@PathVariable String id) {
        return service.listActivities(id);
    }

    @GetMapping("/accounts/{id}/events")
    public List<RewardEvent> events(@PathVariable String id) {
        return service.eventsFor(id);
    }

    @PostMapping("/batch-accrual")
    public BatchAccrualReport batchAccrual(@Valid @RequestBody BatchAccrualRequest request) {
        return service.runBatchAccrual(request);
    }
}
