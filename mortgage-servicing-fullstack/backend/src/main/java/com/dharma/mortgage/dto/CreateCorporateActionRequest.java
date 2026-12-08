package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.CorporateActionType;
import jakarta.validation.constraints.FutureOrPresent;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.time.LocalDate;

public class CreateCorporateActionRequest {
    @NotBlank(message = "cusip is required")
    @Size(min = 9, max = 9, message = "cusip must be exactly 9 characters")
    private String cusip;

    @NotNull(message = "actionType is required")
    private CorporateActionType actionType;

    @NotNull(message = "electionDeadline is required")
    @FutureOrPresent(message = "electionDeadline cannot be in the past")
    private LocalDate electionDeadline;

    public String getCusip() { return cusip; }
    public void setCusip(String cusip) { this.cusip = cusip; }
    public CorporateActionType getActionType() { return actionType; }
    public void setActionType(CorporateActionType actionType) { this.actionType = actionType; }
    public LocalDate getElectionDeadline() { return electionDeadline; }
    public void setElectionDeadline(LocalDate electionDeadline) {
        this.electionDeadline = electionDeadline;
    }
}
