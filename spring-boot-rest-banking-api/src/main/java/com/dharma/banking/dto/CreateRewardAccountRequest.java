package com.dharma.banking.dto;

import jakarta.validation.constraints.NotBlank;

public class CreateRewardAccountRequest {
    @NotBlank(message = "advisorReference is required")
    private String advisorReference;

    public String getAdvisorReference() { return advisorReference; }
    public void setAdvisorReference(String advisorReference) { this.advisorReference = advisorReference; }
}
