package com.dharma.banking.hr;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Synthetic HR engineering module: employee service requests with a
 * ServiceNow-style ticket lifecycle (NEW -> IN_PROGRESS -> RESOLVED -> CLOSED),
 * SLA breach flags, idempotent intake, and append-only audit events.
 * Demo data only; no real employee or Northwestern Mutual data.
 */
public class HrServiceRequestService {
    public enum Status { NEW, IN_PROGRESS, RESOLVED, CLOSED }
    public record Request(String id, String employeeRef, String category, Status status,
                          long createdHour, long slaHours, List<String> events) {}

    private final Map<String, Request> byId = new LinkedHashMap<>();
    private final Map<String, String> idempotency = new LinkedHashMap<>();
    private int seq = 0;

    public Request create(String employeeRef, String category, long createdHour,
                          long slaHours, String idempotencyKey) {
        if (employeeRef == null || employeeRef.isBlank()) throw new IllegalArgumentException("employeeRef required");
        if (category == null || category.isBlank()) throw new IllegalArgumentException("category required");
        if (slaHours <= 0) throw new IllegalArgumentException("slaHours must be positive");
        if (idempotencyKey != null && idempotency.containsKey(idempotencyKey)) {
            return byId.get(idempotency.get(idempotencyKey));
        }
        String id = "HR-" + (++seq);
        List<String> events = new ArrayList<>(List.of("CREATED " + category));
        Request r = new Request(id, employeeRef, category, Status.NEW, createdHour, slaHours, events);
        byId.put(id, r);
        if (idempotencyKey != null) idempotency.put(idempotencyKey, id);
        return r;
    }

    public Request advance(String id, Status next) {
        Request r = byId.get(id);
        if (r == null) throw new IllegalArgumentException("unknown request " + id);
        boolean ok = (r.status() == Status.NEW && next == Status.IN_PROGRESS)
                || (r.status() == Status.IN_PROGRESS && next == Status.RESOLVED)
                || (r.status() == Status.RESOLVED && next == Status.CLOSED);
        if (!ok) throw new IllegalStateException("illegal transition " + r.status() + " -> " + next);
        List<String> events = new ArrayList<>(r.events());
        events.add("STATUS " + r.status() + "->" + next);
        Request updated = new Request(r.id(), r.employeeRef(), r.category(), next,
                r.createdHour(), r.slaHours(), events);
        byId.put(id, updated);
        return updated;
    }

    public boolean slaBreached(String id, long nowHour) {
        Request r = byId.get(id);
        if (r == null) throw new IllegalArgumentException("unknown request " + id);
        if (r.status() == Status.RESOLVED || r.status() == Status.CLOSED) return false;
        return nowHour - r.createdHour() > r.slaHours();
    }

    public List<Request> openByCategory(String category) {
        return byId.values().stream()
                .filter(r -> r.category().equals(category))
                .filter(r -> r.status() == Status.NEW || r.status() == Status.IN_PROGRESS)
                .toList();
    }
}
