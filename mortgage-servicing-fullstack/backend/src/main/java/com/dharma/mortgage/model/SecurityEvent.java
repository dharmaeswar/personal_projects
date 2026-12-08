package com.dharma.mortgage.model;

import java.time.Instant;
import java.util.UUID;

/**
 * One entry in the security event feed: a login failure, an access denial, a
 * policy violation, suspicious activity, or a data export, recorded with its
 * severity and the system that raised it. The feed is the event-driven side
 * of this app — producers record events, the triage panel consumes them, and
 * a downstream consumer would drain the same feed the way a Kafka consumer
 * drains a topic. Events are append-only except for acknowledgement: an
 * acknowledged event stays in the feed so the audit trail is never rewritten.
 * The detail text is caller-supplied and may name accounts or systems, so it
 * is never written to logs; only the type and severity are logged.
 */
public class SecurityEvent {
    private final String id;
    private final SecurityEventType type;
    private final SecuritySeverity severity;
    private final String source;
    private final String detail;
    private final Instant occurredAt;
    private final long sequence;
    private boolean acknowledged;

    public SecurityEvent(SecurityEventType type, SecuritySeverity severity,
            String source, String detail, long sequence) {
        this.id = UUID.randomUUID().toString();
        this.type = type;
        this.severity = severity;
        this.source = source;
        this.detail = detail;
        this.occurredAt = Instant.now();
        this.sequence = sequence;
        this.acknowledged = false;
    }

    public String getId() { return id; }
    public SecurityEventType getType() { return type; }
    public SecuritySeverity getSeverity() { return severity; }
    public String getSource() { return source; }
    public String getDetail() { return detail; }
    public Instant getOccurredAt() { return occurredAt; }
    public long getSequence() { return sequence; }
    public synchronized boolean isAcknowledged() { return acknowledged; }

    /** Marks the event as seen by a triage reviewer. The event itself is kept. */
    public synchronized void acknowledge() {
        this.acknowledged = true;
    }
}
