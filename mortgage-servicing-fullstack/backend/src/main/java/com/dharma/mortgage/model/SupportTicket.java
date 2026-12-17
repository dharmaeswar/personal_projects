package com.dharma.mortgage.model;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * One member/support ticket triaged by a deterministic keyword NLP
 * classifier (December 2026 update for the UnitedHealth Group / Optum
 * Software Engineer (Java Fullstack) role, posting 101279950880).
 * Synthetic demo data only: no real member, no PHI, no Optum system.
 * The stored message is already redacted by the service, so sensitive
 * patterns never persist or reach logs. Status moves are guarded here:
 * OPEN -> IN_PROGRESS -> RESOLVED, or OPEN/IN_PROGRESS -> CANCELLED;
 * RESOLVED and CANCELLED are terminal.
 */
public class SupportTicket {
    private final String id;
    private final String memberRef;
    private final String message;
    private final TicketCategory category;
    private final TicketPriority priority;
    private final double confidence;
    private final List<String> matchedTerms;
    private final Instant createdAt;
    private final long sequence;
    private TicketStatus status;

    public SupportTicket(String memberRef, String message, TicketCategory category,
            TicketPriority priority, double confidence, List<String> matchedTerms,
            long sequence) {
        this.id = UUID.randomUUID().toString();
        this.memberRef = memberRef;
        this.message = message;
        this.category = category;
        this.priority = priority;
        this.confidence = confidence;
        this.matchedTerms = List.copyOf(matchedTerms);
        this.createdAt = Instant.now();
        this.sequence = sequence;
        this.status = TicketStatus.OPEN;
    }

    public synchronized void start() {
        if (status != TicketStatus.OPEN) {
            throw new IllegalStateException("Only an OPEN ticket can be started: " + status);
        }
        status = TicketStatus.IN_PROGRESS;
    }

    public synchronized void resolve() {
        if (status != TicketStatus.IN_PROGRESS) {
            throw new IllegalStateException("Only an IN_PROGRESS ticket can be resolved: " + status);
        }
        status = TicketStatus.RESOLVED;
    }

    public synchronized void cancel() {
        if (status == TicketStatus.RESOLVED || status == TicketStatus.CANCELLED) {
            throw new IllegalStateException("Ticket is already terminal: " + status);
        }
        status = TicketStatus.CANCELLED;
    }

    public String getId() { return id; }
    public String getMemberRef() { return memberRef; }
    public String getMessage() { return message; }
    public TicketCategory getCategory() { return category; }
    public TicketPriority getPriority() { return priority; }
    public double getConfidence() { return confidence; }
    public List<String> getMatchedTerms() { return matchedTerms; }
    public Instant getCreatedAt() { return createdAt; }
    public long getSequence() { return sequence; }
    public synchronized TicketStatus getStatus() { return status; }
}
