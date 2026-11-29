package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.DecisionAction;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

public class CreateDecisionRequest {
    @NotNull(message = "action is required")
    private DecisionAction action;

    @NotBlank(message = "rationale is required")
    private String rationale;

    @NotBlank(message = "consultant is required")
    private String consultant;

    private String idempotencyKey;

    public DecisionAction getAction() { return action; }
    public void setAction(DecisionAction action) { this.action = action; }
    public String getRationale() { return rationale; }
    public void setRationale(String rationale) { this.rationale = rationale; }
    public String getConsultant() { return consultant; }
    public void setConsultant(String consultant) { this.consultant = consultant; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
