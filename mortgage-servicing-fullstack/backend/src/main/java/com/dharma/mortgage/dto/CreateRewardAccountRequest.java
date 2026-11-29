package com.dharma.mortgage.dto;

import jakarta.validation.constraints.NotBlank;

public class CreateRewardAccountRequest {
    @NotBlank(message = "agentId is required")
    private String agentId;

    @NotBlank(message = "displayName is required")
    private String displayName;

    public String getAgentId() { return agentId; }
    public void setAgentId(String agentId) { this.agentId = agentId; }
    public String getDisplayName() { return displayName; }
    public void setDisplayName(String displayName) { this.displayName = displayName; }
}
