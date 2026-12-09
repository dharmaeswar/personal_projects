package com.dharma.banking.rewards;

import java.time.Instant;
import java.util.UUID;

/**
 * One entry in a rewards account's audit log: written in the same step as
 * the activity it describes, append-only, never edited afterwards. It models
 * the publish contract a Kafka producer would drain (same account id as the
 * key, so one account's events stay in write order); no broker is involved.
 */
public class RewardEvent {
    private final String id;
    private final String type;
    private final String accountId;
    private final String activityId;
    private final String summary;
    private final Instant createdAt;

    public RewardEvent(String type, String accountId, String activityId, String summary) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.accountId = accountId;
        this.activityId = activityId;
        this.summary = summary;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getType() { return type; }
    public String getAccountId() { return accountId; }
    public String getActivityId() { return activityId; }
    public String getSummary() { return summary; }
    public Instant getCreatedAt() { return createdAt; }

    /** Ordering key: every event for one account shares the account id. */
    public String partitionKey() { return accountId; }
}
