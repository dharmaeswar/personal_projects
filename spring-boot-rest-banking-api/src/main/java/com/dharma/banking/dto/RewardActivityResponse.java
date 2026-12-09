package com.dharma.banking.dto;

import com.dharma.banking.rewards.RewardActivity;
import java.time.Instant;

public class RewardActivityResponse {
    private final String id;
    private final String accountId;
    private final String type;
    private final long points;
    private final String source;
    private final String status;
    private final String reason;
    private final Instant createdAt;

    public RewardActivityResponse(RewardActivity activity) {
        this.id = activity.getId();
        this.accountId = activity.getAccountId();
        this.type = activity.getType().name();
        this.points = activity.getPoints();
        this.source = activity.getSource();
        this.status = activity.getStatus().name();
        this.reason = activity.getReason();
        this.createdAt = activity.getCreatedAt();
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public String getType() { return type; }
    public long getPoints() { return points; }
    public String getSource() { return source; }
    public String getStatus() { return status; }
    public String getReason() { return reason; }
    public Instant getCreatedAt() { return createdAt; }
}
