package com.dharma.mortgage.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

public class EarnPointsRequest {
    @Min(value = 1, message = "points must be at least 1")
    @Max(value = 10000, message = "points must be at most 10000")
    private long points;

    @NotBlank(message = "activity is required")
    private String activity;

    private String idempotencyKey;

    public long getPoints() { return points; }
    public void setPoints(long points) { this.points = points; }
    public String getActivity() { return activity; }
    public void setActivity(String activity) { this.activity = activity; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
