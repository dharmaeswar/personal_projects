package com.dharma.mortgage;

import com.dharma.mortgage.dto.RecordSecurityEventRequest;
import com.dharma.mortgage.dto.SecurityEventResponse;
import com.dharma.mortgage.model.SecurityEventType;
import com.dharma.mortgage.model.SecuritySeverity;
import com.dharma.mortgage.service.SecurityEventNotFoundException;
import com.dharma.mortgage.service.SecurityEventService;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class SecurityEventServiceTest {
    private final SecurityEventService service = new SecurityEventService();

    private RecordSecurityEventRequest eventRequest(SecurityEventType type,
            SecuritySeverity severity, String source, String detail) {
        RecordSecurityEventRequest request = new RecordSecurityEventRequest();
        request.setType(type);
        request.setSeverity(severity);
        request.setSource(source);
        request.setDetail(detail);
        return request;
    }

    @Test
    void recordedEventStartsUnacknowledged() {
        var event = service.recordEvent(eventRequest(SecurityEventType.LOGIN_FAILURE,
                SecuritySeverity.MEDIUM, "auth-service", "5 failed logins for one account"));
        assertFalse(event.isAcknowledged());
        assertEquals(SecurityEventType.LOGIN_FAILURE, event.getType());
        assertEquals(SecuritySeverity.MEDIUM, event.getSeverity());
        assertEquals("auth-service", event.getSource());
    }

    @Test
    void listReturnsNewestFirst() {
        service.recordEvent(eventRequest(SecurityEventType.LOGIN_FAILURE,
                SecuritySeverity.LOW, "auth-service", "first failure"));
        var second = service.recordEvent(eventRequest(SecurityEventType.ACCESS_DENIED,
                SecuritySeverity.HIGH, "api-gateway", "denied admin path"));
        var events = service.listEvents();
        assertEquals(2, events.size());
        assertEquals(second.getId(), events.get(0).getId());
    }

    @Test
    void severityFilterKeepsOnlyMatchingEvents() {
        service.recordEvent(eventRequest(SecurityEventType.LOGIN_FAILURE,
                SecuritySeverity.LOW, "auth-service", "one failure"));
        service.recordEvent(eventRequest(SecurityEventType.SUSPICIOUS_ACTIVITY,
                SecuritySeverity.CRITICAL, "waf", "burst from one address"));
        var critical = service.listEventsBySeverity(SecuritySeverity.CRITICAL);
        assertEquals(1, critical.size());
        assertEquals(SecurityEventType.SUSPICIOUS_ACTIVITY, critical.get(0).getType());
    }

    @Test
    void acknowledgeFlipsTheFlagAndLeavesTheEventInTheFeed() {
        var event = service.recordEvent(eventRequest(SecurityEventType.POLICY_VIOLATION,
                SecuritySeverity.HIGH, "policy-engine", "export above the allowed size"));
        var acknowledged = service.acknowledge(event.getId());
        assertTrue(acknowledged.isAcknowledged());
        assertEquals(1, service.listEvents().size());
        var summary = service.summary();
        assertEquals(1, summary.getTotalEvents());
        assertEquals(0, summary.getUnacknowledged());
    }

    @Test
    void acknowledgeUnknownIdThrows() {
        assertThrows(SecurityEventNotFoundException.class,
                () -> service.acknowledge("no-such-event"));
    }

    @Test
    void summaryCountsBySeverityAndType() {
        service.recordEvent(eventRequest(SecurityEventType.LOGIN_FAILURE,
                SecuritySeverity.LOW, "auth-service", "one failure"));
        service.recordEvent(eventRequest(SecurityEventType.LOGIN_FAILURE,
                SecuritySeverity.LOW, "auth-service", "another failure"));
        service.recordEvent(eventRequest(SecurityEventType.DATA_EXPORT,
                SecuritySeverity.HIGH, "export-service", "large nightly export"));
        var summary = service.summary();
        assertEquals(3, summary.getTotalEvents());
        assertEquals(3, summary.getUnacknowledged());
        assertEquals(2, summary.getCountsBySeverity().get(SecuritySeverity.LOW));
        assertEquals(1, summary.getCountsBySeverity().get(SecuritySeverity.HIGH));
        assertEquals(0, summary.getCountsBySeverity().get(SecuritySeverity.CRITICAL));
        assertEquals(2, summary.getCountsByType().get(SecurityEventType.LOGIN_FAILURE));
        assertEquals(1, summary.getCountsByType().get(SecurityEventType.DATA_EXPORT));
    }
}
