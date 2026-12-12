package com.dharma.banking.enterprise;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.UUID;
import org.junit.jupiter.api.Test;

class ServiceRequestGuardTest {

    private final ServiceRequestGuard guard = new ServiceRequestGuard();
    private final String correlationId = UUID.randomUUID().toString();
    private static final long NOW = 1_800_000_000L;

    private String token(long expiry, String scopes) {
        return "Bearer demo." + expiry + "." + scopes;
    }

    @Test
    void allowsValidPrincipalTokenAndScope() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW + 600, "accounts.read,accounts.write"),
                correlationId, "accounts.read", NOW);
        assertTrue(d.allowed());
        assertEquals(200, d.httpStatus());
        assertEquals("EXAMPLE.COM", d.realm());
        assertEquals(2, d.scopes().size());
    }

    @Test
    void rejectsMissingCorrelationId() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW + 600, "accounts.read"), null, "accounts.read", NOW);
        assertFalse(d.allowed());
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsNonUuidCorrelationId() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW + 600, "accounts.read"), "not-a-uuid", "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsPrincipalWithoutRealm() {
        ServiceRequestGuard.Decision d = guard.check("dharma",
                token(NOW + 600, "accounts.read"), correlationId, "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsLowercaseRealm() {
        ServiceRequestGuard.Decision d = guard.check("dharma@example.com",
                token(NOW + 600, "accounts.read"), correlationId, "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsMissingBearerToken() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                null, correlationId, "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsMalformedToken() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                "Bearer abc.def", correlationId, "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void rejectsExpiredToken() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW - 1, "accounts.read"), correlationId, "accounts.read", NOW);
        assertFalse(d.allowed());
        assertEquals(401, d.httpStatus());
        assertEquals("token expired", d.reason());
    }

    @Test
    void rejectsTokenExpiringExactlyNow() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW, "accounts.read"), correlationId, "accounts.read", NOW);
        assertEquals(401, d.httpStatus());
    }

    @Test
    void missingScopeIs403Not401() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW + 600, "accounts.write"), correlationId, "accounts.read", NOW);
        assertFalse(d.allowed());
        assertEquals(403, d.httpStatus());
    }

    @Test
    void emptyScopesAreDeniedForScopedCall() {
        ServiceRequestGuard.Decision d = guard.check("dharma@EXAMPLE.COM",
                token(NOW + 600, ""), correlationId, "accounts.read", NOW);
        assertEquals(403, d.httpStatus());
        assertTrue(d.scopes().isEmpty());
    }
}
