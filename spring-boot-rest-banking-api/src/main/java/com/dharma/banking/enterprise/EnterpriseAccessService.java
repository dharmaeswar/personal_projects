package com.dharma.banking.enterprise;

import java.time.Instant;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import org.springframework.stereotype.Service;

/**
 * Runs the {@link ServiceRequestGuard} and keeps an append-only audit log of
 * every decision, so a denied enterprise request can be traced by correlation
 * id instead of vanishing. In-memory and synthetic, like the rest of this API.
 */
@Service
public class EnterpriseAccessService {

    /** One audited guard decision. Never stores the token itself. */
    public record AccessEvent(boolean allowed, int httpStatus, String reason,
                              String principal, String correlationId, Instant at) {
    }

    private final ServiceRequestGuard guard = new ServiceRequestGuard();
    private final List<AccessEvent> events = new CopyOnWriteArrayList<>();

    public ServiceRequestGuard.Decision check(String principal, String authorization,
                                              String correlationId, String requiredScope) {
        ServiceRequestGuard.Decision decision = guard.check(
                principal, authorization, correlationId, requiredScope,
                Instant.now().getEpochSecond());
        events.add(new AccessEvent(decision.allowed(), decision.httpStatus(),
                decision.reason(), decision.principal(), decision.correlationId(),
                Instant.now()));
        return decision;
    }

    public List<AccessEvent> events() {
        return List.copyOf(events);
    }
}
