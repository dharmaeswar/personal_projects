package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.SupportTicket;
import com.dharma.mortgage.model.TicketCategory;
import com.dharma.mortgage.model.TicketPriority;
import com.dharma.mortgage.model.TicketStatus;
import java.time.Instant;
import java.util.List;

public class SupportTicketResponse {
    private final String id;
    private final String memberRef;
    private final String message;
    private final TicketCategory category;
    private final TicketPriority priority;
    private final double confidence;
    private final List<String> matchedTerms;
    private final TicketStatus status;
    private final Instant createdAt;

    public SupportTicketResponse(SupportTicket ticket) {
        this.id = ticket.getId();
        this.memberRef = ticket.getMemberRef();
        this.message = ticket.getMessage();
        this.category = ticket.getCategory();
        this.priority = ticket.getPriority();
        this.confidence = ticket.getConfidence();
        this.matchedTerms = ticket.getMatchedTerms();
        this.status = ticket.getStatus();
        this.createdAt = ticket.getCreatedAt();
    }

    public String getId() { return id; }
    public String getMemberRef() { return memberRef; }
    public String getMessage() { return message; }
    public TicketCategory getCategory() { return category; }
    public TicketPriority getPriority() { return priority; }
    public double getConfidence() { return confidence; }
    public List<String> getMatchedTerms() { return matchedTerms; }
    public TicketStatus getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
}
