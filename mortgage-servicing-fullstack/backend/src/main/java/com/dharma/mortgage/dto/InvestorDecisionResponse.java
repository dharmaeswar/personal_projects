package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.DecisionAction;
import com.dharma.mortgage.model.InvestorDecision;
import java.time.LocalDateTime;

public class InvestorDecisionResponse {
    private final String id;
    private final String poolId;
    private final DecisionAction action;
    private final String rationale;
    private final String consultant;
    private final LocalDateTime decidedAt;

    public InvestorDecisionResponse(InvestorDecision decision) {
        this.id = decision.getId();
        this.poolId = decision.getPoolId();
        this.action = decision.getAction();
        this.rationale = decision.getRationale();
        this.consultant = decision.getConsultant();
        this.decidedAt = decision.getDecidedAt();
    }

    public String getId() { return id; }
    public String getPoolId() { return poolId; }
    public DecisionAction getAction() { return action; }
    public String getRationale() { return rationale; }
    public String getConsultant() { return consultant; }
    public LocalDateTime getDecidedAt() { return decidedAt; }
}
