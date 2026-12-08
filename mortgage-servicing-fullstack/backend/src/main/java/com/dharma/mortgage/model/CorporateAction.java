package com.dharma.mortgage.model;

import java.time.LocalDate;
import java.util.UUID;

/**
 * A corporate action on a held security: a dividend, split, merger, or
 * rights offering with an election deadline. The deadline cannot be in the
 * past when the action is recorded, and a processed action is terminal —
 * it cannot move back to an earlier status.
 */
public class CorporateAction {
    private final String id;
    private final String cusip;
    private final CorporateActionType actionType;
    private final LocalDate electionDeadline;
    private CorporateActionStatus status;

    public CorporateAction(String cusip, CorporateActionType actionType,
            LocalDate electionDeadline) {
        if (cusip == null || cusip.length() != 9) {
            throw new IllegalArgumentException("CUSIP must be exactly 9 characters");
        }
        if (electionDeadline == null || electionDeadline.isBefore(LocalDate.now())) {
            throw new IllegalArgumentException("Election deadline cannot be in the past");
        }
        this.id = UUID.randomUUID().toString();
        this.cusip = cusip;
        this.actionType = actionType;
        this.electionDeadline = electionDeadline;
        this.status = CorporateActionStatus.ANNOUNCED;
    }

    public String getId() { return id; }
    public String getCusip() { return cusip; }
    public CorporateActionType getActionType() { return actionType; }
    public LocalDate getElectionDeadline() { return electionDeadline; }
    public synchronized CorporateActionStatus getStatus() { return status; }

    /** Opens the election window. Only an announced action can be opened. */
    public synchronized void openElection() {
        if (status != CorporateActionStatus.ANNOUNCED) {
            throw new IllegalStateException(
                    "Only an announced action can open its election window");
        }
        this.status = CorporateActionStatus.ELECTION_OPEN;
    }

    /** Marks the action processed. Only an open election can be processed. */
    public synchronized void markProcessed() {
        if (status != CorporateActionStatus.ELECTION_OPEN) {
            throw new IllegalStateException(
                    "Only an action with an open election can be processed");
        }
        this.status = CorporateActionStatus.PROCESSED;
    }
}
