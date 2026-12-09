package com.dharma.banking.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

public class RewardPointsRequest {
    @Min(value = 1, message = "points must be at least 1")
    private long points;

    @NotBlank(message = "source is required")
    private String source;

    /** Client-supplied idempotency key: replaying the same key returns the original activity. */
    private String idempotencyKey;

    public long getPoints() { return points; }
    public void setPoints(long points) { this.points = points; }
    public String getSource() { return source; }
    public void setSource(String source) { this.source = source; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
