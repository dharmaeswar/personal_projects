package com.dharma.banking.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.List;

public class BatchAccrualRequest {
    @NotNull(message = "entries is required")
    @Valid
    private List<AccrualEntry> entries;

    public List<AccrualEntry> getEntries() { return entries; }
    public void setEntries(List<AccrualEntry> entries) { this.entries = entries; }

    public static class AccrualEntry {
        @NotBlank(message = "accountId is required")
        private String accountId;

        private long points;

        @NotBlank(message = "source is required")
        private String source;

        /** Client-supplied idempotency key: replaying the same key within a batch accrues once. */
        private String idempotencyKey;

        public String getAccountId() { return accountId; }
        public void setAccountId(String accountId) { this.accountId = accountId; }
        public long getPoints() { return points; }
        public void setPoints(long points) { this.points = points; }
        public String getSource() { return source; }
        public void setSource(String source) { this.source = source; }
        public String getIdempotencyKey() { return idempotencyKey; }
        public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
    }
}
