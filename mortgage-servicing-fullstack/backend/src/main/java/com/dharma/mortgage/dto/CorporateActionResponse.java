package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.CorporateAction;
import com.dharma.mortgage.model.CorporateActionStatus;
import com.dharma.mortgage.model.CorporateActionType;
import java.time.LocalDate;

public class CorporateActionResponse {
    private final String id;
    private final String cusip;
    private final CorporateActionType actionType;
    private final LocalDate electionDeadline;
    private final CorporateActionStatus status;

    public CorporateActionResponse(CorporateAction action) {
        this.id = action.getId();
        this.cusip = action.getCusip();
        this.actionType = action.getActionType();
        this.electionDeadline = action.getElectionDeadline();
        this.status = action.getStatus();
    }

    public String getId() { return id; }
    public String getCusip() { return cusip; }
    public CorporateActionType getActionType() { return actionType; }
    public LocalDate getElectionDeadline() { return electionDeadline; }
    public CorporateActionStatus getStatus() { return status; }
}
