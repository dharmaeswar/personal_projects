package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.RecordSecurityEventRequest;
import com.dharma.mortgage.dto.SecurityEventResponse;
import com.dharma.mortgage.dto.SecurityEventSummaryResponse;
import com.dharma.mortgage.model.SecurityEvent;
import com.dharma.mortgage.model.SecurityEventType;
import com.dharma.mortgage.model.SecuritySeverity;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.atomic.AtomicLong;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * The security event feed: producers record events, triage reads them newest
 * first, and acknowledgement marks an event seen without deleting it, so the
 * audit trail is never rewritten. Rules enforced here and not in the
 * controller:
 * <ul>
 *   <li>Events are append-only; only acknowledgement mutates an event.</li>
 *   <li>The feed lists newest first, by a monotonic sequence, so two events
 *       recorded in the same instant still come back in arrival order.</li>
 *   <li>Logs carry only the event type and severity — never the detail text
 *       or the source — because either may name accounts or systems.</li>
 * </ul>
 * The feed is in-process: it models the publish contract a Kafka topic
 * would carry, and a SIEM-style consumer would drain the same events.
 * It is <b>not</b> a Kafka deployment.
 */
@Service
public class SecurityEventService {
    private static final Logger log = LoggerFactory.getLogger(SecurityEventService.class);
    private final ConcurrentMap<String, SecurityEvent> store = new ConcurrentHashMap<>();
    private final AtomicLong sequence = new AtomicLong(0);

    public SecurityEventResponse recordEvent(RecordSecurityEventRequest request) {
        SecurityEvent event = new SecurityEvent(request.getType(), request.getSeverity(),
                request.getSource(), request.getDetail(), sequence.incrementAndGet());
        store.put(event.getId(), event);
        log.info("Security event recorded type={} severity={}",
                request.getType(), request.getSeverity());
        return new SecurityEventResponse(event);
    }

    public List<SecurityEventResponse> listEvents() {
        return store.values().stream()
                .sorted(Comparator.comparingLong(SecurityEvent::getSequence).reversed())
                .map(SecurityEventResponse::new)
                .toList();
    }

    public List<SecurityEventResponse> listEventsBySeverity(SecuritySeverity severity) {
        return listEvents().stream()
                .filter(event -> event.getSeverity() == severity)
                .toList();
    }

    public SecurityEventResponse acknowledge(String id) {
        SecurityEvent event = requireEvent(id);
        event.acknowledge();
        log.info("Security event acknowledged type={} severity={}",
                event.getType(), event.getSeverity());
        return new SecurityEventResponse(event);
    }

    public SecurityEventSummaryResponse summary() {
        Map<SecuritySeverity, Long> bySeverity = new EnumMap<>(SecuritySeverity.class);
        for (SecuritySeverity severity : SecuritySeverity.values()) {
            bySeverity.put(severity, 0L);
        }
        Map<SecurityEventType, Long> byType = new EnumMap<>(SecurityEventType.class);
        for (SecurityEventType type : SecurityEventType.values()) {
            byType.put(type, 0L);
        }
        long unacknowledged = 0;
        for (SecurityEvent event : store.values()) {
            bySeverity.merge(event.getSeverity(), 1L, Long::sum);
            byType.merge(event.getType(), 1L, Long::sum);
            if (!event.isAcknowledged()) {
                unacknowledged++;
            }
        }
        return new SecurityEventSummaryResponse(store.size(), unacknowledged,
                bySeverity, byType);
    }

    private SecurityEvent requireEvent(String id) {
        SecurityEvent event = store.get(id);
        if (event == null) {
            throw new SecurityEventNotFoundException(id);
        }
        return event;
    }
}
