package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.SecurityEventType;
import com.dharma.mortgage.model.SecuritySeverity;
import java.util.Map;

public class SecurityEventSummaryResponse {
    private final long totalEvents;
    private final long unacknowledged;
    private final Map<SecuritySeverity, Long> countsBySeverity;
    private final Map<SecurityEventType, Long> countsByType;

    public SecurityEventSummaryResponse(long totalEvents, long unacknowledged,
            Map<SecuritySeverity, Long> countsBySeverity,
            Map<SecurityEventType, Long> countsByType) {
        this.totalEvents = totalEvents;
        this.unacknowledged = unacknowledged;
        this.countsBySeverity = countsBySeverity;
        this.countsByType = countsByType;
    }

    public long getTotalEvents() { return totalEvents; }
    public long getUnacknowledged() { return unacknowledged; }
    public Map<SecuritySeverity, Long> getCountsBySeverity() { return countsBySeverity; }
    public Map<SecurityEventType, Long> getCountsByType() { return countsByType; }
}
