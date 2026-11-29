package com.dharma.mortgage.model;

import java.time.LocalDateTime;
import java.util.UUID;

/**
 * A consultant/investor decision on one pool: hold, watch, or divest, with the
 * reasoning written down so a later reviewer can see why the call was made.
 * Decisions are append-only; nothing edits or deletes one after it is recorded.
 */
public class InvestorDecision {
    private final String id;
    private final String poolId;
    private final DecisionAction action;
    private final String rationale;
    private final String consultant;
    private final LocalDateTime decidedAt;
    private final String idempotencyKey;

    public InvestorDecision(String poolId, DecisionAction action, String rationale,
                            String consultant, String idempotencyKey) {
        this.id = UUID.randomUUID().toString();
        this.poolId = poolId;
        this.action = action;
        this.rationale = rationale;
        this.consultant = consultant;
        this.decidedAt = LocalDateTime.now();
        this.idempotencyKey = idempotencyKey;
    }

    public String getId() { return id; }
    public String getPoolId() { return poolId; }
    public DecisionAction getAction() { return action; }
    public String getRationale() { return rationale; }
    public String getConsultant() { return consultant; }
    public LocalDateTime getDecidedAt() { return decidedAt; }
    public String getIdempotencyKey() { return idempotencyKey; }
}
