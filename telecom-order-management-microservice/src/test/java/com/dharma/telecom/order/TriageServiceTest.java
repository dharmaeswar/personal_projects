package com.dharma.telecom.order;

import com.dharma.telecom.order.model.FailureType;
import com.dharma.telecom.order.model.Incident;
import com.dharma.telecom.order.service.TriageService;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class TriageServiceTest {

    @Test
    void severityFollowsFailureType() {
        TriageService triage = new TriageService();
        assertEquals("P1", triage.recordIncident("o1", FailureType.DOWNSTREAM_5XX, "500").getSeverity());
        assertEquals("P1", triage.recordIncident("o2", FailureType.CIRCUIT_OPEN, "open").getSeverity());
        assertEquals("P2", triage.recordIncident("o3", FailureType.DOWNSTREAM_TIMEOUT, "timeout").getSeverity());
        assertEquals("P3", triage.recordIncident("o4", FailureType.VALIDATION, "bad plan").getSeverity());
        assertEquals("P3", triage.recordIncident("o5", FailureType.DUPLICATE, "dup").getSeverity());
    }

    @Test
    void openQueueIsP1FirstThenOldest() throws InterruptedException {
        TriageService triage = new TriageService();
        Incident p3 = triage.recordIncident("o1", FailureType.VALIDATION, "bad plan");
        Thread.sleep(5);
        Incident p1 = triage.recordIncident("o2", FailureType.DOWNSTREAM_5XX, "500");
        Thread.sleep(5);
        Incident p2 = triage.recordIncident("o3", FailureType.DOWNSTREAM_TIMEOUT, "timeout");
        List<Incident> queue = triage.openQueue();
        assertEquals(List.of(p1.getId(), p2.getId(), p3.getId()),
                queue.stream().map(Incident::getId).toList());
    }

    @Test
    void resolveRemovesFromQueueAndKeepsNote() {
        TriageService triage = new TriageService();
        Incident incident = triage.recordIncident("o1", FailureType.DOWNSTREAM_TIMEOUT, "timeout");
        Optional<Incident> resolved = triage.resolve(incident.getId(), "downstream restored");
        assertTrue(resolved.isPresent());
        assertTrue(resolved.get().isResolved());
        assertEquals("downstream restored", resolved.get().getResolutionNote());
        assertTrue(triage.openQueue().isEmpty());
        assertTrue(triage.resolve("missing", "x").isEmpty());
    }

    @Test
    void openCountsByTypeSurfaceRecurringDefects() {
        TriageService triage = new TriageService();
        triage.recordIncident("o1", FailureType.DOWNSTREAM_TIMEOUT, "t1");
        triage.recordIncident("o2", FailureType.DOWNSTREAM_TIMEOUT, "t2");
        triage.recordIncident("o3", FailureType.VALIDATION, "v1");
        Map<FailureType, Long> counts = triage.openCountsByType();
        assertEquals(2L, counts.get(FailureType.DOWNSTREAM_TIMEOUT));
        assertEquals(1L, counts.get(FailureType.VALIDATION));
    }

    @Test
    void incidentsForOrderAreInTimeOrder() {
        TriageService triage = new TriageService();
        triage.recordIncident("o1", FailureType.VALIDATION, "first");
        triage.recordIncident("o2", FailureType.VALIDATION, "other order");
        triage.recordIncident("o1", FailureType.DOWNSTREAM_TIMEOUT, "second");
        List<Incident> forOrder = triage.incidentsForOrder("o1");
        assertEquals(2, forOrder.size());
        assertEquals("first", forOrder.get(0).getDetail());
        assertEquals("second", forOrder.get(1).getDetail());
    }
}
