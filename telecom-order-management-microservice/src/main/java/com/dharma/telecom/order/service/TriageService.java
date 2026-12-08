package com.dharma.telecom.order.service;

import com.dharma.telecom.order.model.FailureType;
import com.dharma.telecom.order.model.Incident;
import org.springframework.stereotype.Component;

import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Defect triage: every failed order gets an incident with a classified root
 * cause (the same taxonomy as FailureType) and a severity. The open queue is
 * sorted P1 first, then oldest first — the order a triage engineer works it.
 * Root-cause analysis is the incident detail plus the order's failure reason;
 * patterns across incidents (same failure type, same plan) are counted so
 * recurring defects surface instead of being triaged one by one.
 */
@Component
public class TriageService {

    private final Map<String, Incident> incidents = new ConcurrentHashMap<>();

    public Incident recordIncident(String orderId, FailureType type, String detail) {
        Incident incident = new Incident(orderId, type, detail);
        incidents.put(incident.getId(), incident);
        return incident;
    }

    public List<Incident> openQueue() {
        return incidents.values().stream()
                .filter(i -> !i.isResolved())
                .sorted(Comparator.comparing(Incident::getSeverity)
                        .thenComparing(Incident::getCreatedAt))
                .toList();
    }

    public List<Incident> incidentsForOrder(String orderId) {
        return incidents.values().stream()
                .filter(i -> i.getOrderId().equals(orderId))
                .sorted(Comparator.comparing(Incident::getCreatedAt))
                .toList();
    }

    public Optional<Incident> resolve(String incidentId, String note) {
        Incident incident = incidents.get(incidentId);
        if (incident == null) {
            return Optional.empty();
        }
        incident.resolve(note);
        return Optional.of(incident);
    }

    /** Recurring-defect view: how many open incidents share each failure type. */
    public Map<FailureType, Long> openCountsByType() {
        return incidents.values().stream()
                .filter(i -> !i.isResolved())
                .collect(java.util.stream.Collectors.groupingBy(
                        Incident::getFailureType, java.util.stream.Collectors.counting()));
    }
}
