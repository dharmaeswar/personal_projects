package com.dharma.banking.dto;

import java.util.List;

/**
 * The result of one batch accrual run. Reconciliation is built in: applied +
 * quarantined must equal entriesReceived, and totalPointsApplied must equal
 * the points actually added to accounts. A clean run has no quarantined
 * entries.
 */
public class BatchAccrualReport {
    private final int entriesReceived;
    private final int applied;
    private final int quarantined;
    private final long totalPointsApplied;
    private final boolean clean;
    private final List<QuarantinedEntry> quarantinedEntries;

    public BatchAccrualReport(int entriesReceived, int applied,
                              List<QuarantinedEntry> quarantinedEntries,
                              long totalPointsApplied) {
        this.entriesReceived = entriesReceived;
        this.applied = applied;
        this.quarantinedEntries = List.copyOf(quarantinedEntries);
        this.quarantined = quarantinedEntries.size();
        this.totalPointsApplied = totalPointsApplied;
        this.clean = quarantinedEntries.isEmpty();
    }

    public int getEntriesReceived() { return entriesReceived; }
    public int getApplied() { return applied; }
    public int getQuarantined() { return quarantined; }
    public long getTotalPointsApplied() { return totalPointsApplied; }
    public boolean isClean() { return clean; }
    public List<QuarantinedEntry> getQuarantinedEntries() { return quarantinedEntries; }

    public static class QuarantinedEntry {
        private final String accountId;
        private final long points;
        private final String reason;

        public QuarantinedEntry(String accountId, long points, String reason) {
            this.accountId = accountId;
            this.points = points;
            this.reason = reason;
        }

        public String getAccountId() { return accountId; }
        public long getPoints() { return points; }
        public String getReason() { return reason; }
    }
}
