package com.dharma.mortgage.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

public class RedeemPointsRequest {
    @Min(value = 1, message = "points must be at least 1")
    private long points;

    @NotBlank(message = "reward is required")
    private String reward;

    public long getPoints() { return points; }
    public void setPoints(long points) { this.points = points; }
    public String getReward() { return reward; }
    public void setReward(String reward) { this.reward = reward; }
}
