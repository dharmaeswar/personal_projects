package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.TicketCategory;
import com.dharma.mortgage.model.TicketPriority;
import com.dharma.mortgage.model.TicketStatus;
import java.util.Map;

public class SupportTicketSummaryResponse {
    private final long totalTickets;
    private final long openTickets;
    private final Map<TicketCategory, Long> countsByCategory;
    private final Map<TicketPriority, Long> countsByPriority;
    private final Map<TicketStatus, Long> countsByStatus;

    public SupportTicketSummaryResponse(long totalTickets, long openTickets,
            Map<TicketCategory, Long> countsByCategory,
            Map<TicketPriority, Long> countsByPriority,
            Map<TicketStatus, Long> countsByStatus) {
        this.totalTickets = totalTickets;
        this.openTickets = openTickets;
        this.countsByCategory = countsByCategory;
        this.countsByPriority = countsByPriority;
        this.countsByStatus = countsByStatus;
    }

    public long getTotalTickets() { return totalTickets; }
    public long getOpenTickets() { return openTickets; }
    public Map<TicketCategory, Long> getCountsByCategory() { return countsByCategory; }
    public Map<TicketPriority, Long> getCountsByPriority() { return countsByPriority; }
    public Map<TicketStatus, Long> getCountsByStatus() { return countsByStatus; }
}
