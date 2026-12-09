package com.dharma.banking.rewards;

import java.time.Instant;
import java.util.UUID;

/**
 * One points movement on a rewards account: an earn or a redeem. A redeem
 * past the balance is recorded as DECLINED with reason INSUFFICIENT_POINTS —
 * a decline is a business outcome, not an error — and the balance is left
 * untouched. Every activity is kept, including declines, so the account's
 * full history replays in write order.
 */
public class RewardActivity {
    public enum Type {
        EARN, REDEEM
    }

    public enum Status {
        APPLIED, DECLINED
    }

    private final String id;
    private final String accountId;
    private final Type type;
    private final long points;
    private final String source;
    private final Status status;
    private final String reason;
    private final String idempotencyKey;
    private final Instant createdAt;

    public RewardActivity(String accountId, Type type, long points, String source,
                          Status status, String reason, String idempotencyKey) {
        this.id = UUID.randomUUID().toString();
        this.accountId = accountId;
        this.type = type;
        this.points = points;
        this.source = source;
        this.status = status;
        this.reason = reason;
        this.idempotencyKey = idempotencyKey;
        this.createdAt = Instant.now();
    }

    public String getId() { return id; }
    public String getAccountId() { return accountId; }
    public Type getType() { return type; }
    public long getPoints() { return points; }
    public String getSource() { return source; }
    public Status getStatus() { return status; }
    public String getReason() { return reason; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public Instant getCreatedAt() { return createdAt; }
}
