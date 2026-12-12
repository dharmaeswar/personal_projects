package com.dharma.banking.enterprise;

import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Enterprise service-request guard, added Dec 12, 2026 for the Morgan Stanley
 * Associate, Software Engineer role (JR037440, Alpharetta GA), whose JD names
 * Java EE / Spring Boot WebServices secured with Kerberos, OAuth2, SiteMinder
 * and SPNEGO.
 *
 * This models the request-shape checks such a service performs before business
 * logic runs: a Kerberos-style principal (user@REALM), an OAuth2-style bearer
 * token carrying an expiry and scopes, and a correlation id for tracing.
 * It is NOT a Kerberos, SPNEGO, SiteMinder or OAuth2 implementation: there is
 * no ticket validation, no token signature check and no identity provider.
 * The demo token format is {@code Bearer demo.<expiryEpochSeconds>.<scope,scope>}
 * so the expiry/scope logic is testable without secrets. All data is synthetic.
 */
public class ServiceRequestGuard {

    private static final Pattern PRINCIPAL =
            Pattern.compile("[A-Za-z0-9._-]+@[A-Z0-9]+(\\.[A-Z0-9]+)*");

    /** Outcome of one guard check. httpStatus is 200, 401 or 403. */
    public record Decision(boolean allowed, int httpStatus, String reason,
                           String principal, String realm, List<String> scopes,
                           String correlationId) {
    }

    public Decision check(String principalHeader, String authorizationHeader,
                          String correlationId, String requiredScope,
                          long nowEpochSeconds) {
        if (correlationId == null || correlationId.isBlank()) {
            return deny(401, "missing correlation id", principalHeader, correlationId);
        }
        try {
            UUID.fromString(correlationId.trim());
        } catch (IllegalArgumentException ex) {
            return deny(401, "correlation id is not a UUID", principalHeader, correlationId);
        }
        if (principalHeader == null || !PRINCIPAL.matcher(principalHeader.trim()).matches()) {
            return deny(401, "principal must be user@REALM", principalHeader, correlationId);
        }
        String principal = principalHeader.trim();
        String realm = principal.substring(principal.indexOf('@') + 1);

        if (authorizationHeader == null || !authorizationHeader.startsWith("Bearer ")) {
            return new Decision(false, 401, "missing bearer token", principal, realm,
                    List.of(), correlationId);
        }
        // Limit 3: scope names themselves contain dots (e.g. accounts.read).
        String[] parts = authorizationHeader.substring("Bearer ".length()).trim().split("\\.", 3);
        if (parts.length != 3 || !"demo".equals(parts[0])) {
            return new Decision(false, 401, "malformed bearer token", principal, realm,
                    List.of(), correlationId);
        }
        long expiry;
        try {
            expiry = Long.parseLong(parts[1]);
        } catch (NumberFormatException ex) {
            return new Decision(false, 401, "token expiry is not a number", principal, realm,
                    List.of(), correlationId);
        }
        List<String> scopes = parts[2].isBlank()
                ? List.of()
                : Arrays.stream(parts[2].split(",")).map(String::trim)
                        .filter(s -> !s.isEmpty()).toList();
        if (expiry <= nowEpochSeconds) {
            return new Decision(false, 401, "token expired", principal, realm,
                    scopes, correlationId);
        }
        if (requiredScope != null && !scopes.contains(requiredScope)) {
            return new Decision(false, 403, "missing required scope: " + requiredScope,
                    principal, realm, scopes, correlationId);
        }
        return new Decision(true, 200, "allowed", principal, realm, scopes, correlationId);
    }

    private Decision deny(int status, String reason, String principal, String correlationId) {
        return new Decision(false, status, reason, principal, null, List.of(), correlationId);
    }
}
