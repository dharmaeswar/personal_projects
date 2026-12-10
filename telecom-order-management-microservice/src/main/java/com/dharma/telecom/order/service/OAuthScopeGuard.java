package com.dharma.telecom.order.service;

import java.util.Arrays;
import java.util.Set;
import java.util.stream.Collectors;

/** OAuth2-style bearer scope check: header "Bearer scope1 scope2" (demo, no token validation claimed). */
public class OAuthScopeGuard {
    public boolean hasScope(String authorizationHeader, String requiredScope) {
        if (authorizationHeader == null || !authorizationHeader.startsWith("Bearer ")) return false;
        Set<String> scopes = Arrays.stream(authorizationHeader.substring(7).trim().split("\\s+"))
                .filter(s -> !s.isBlank()).collect(Collectors.toSet());
        return scopes.contains(requiredScope);
    }
    public void requireScope(String authorizationHeader, String requiredScope) {
        if (!hasScope(authorizationHeader, requiredScope))
            throw new SecurityException("missing required scope: " + requiredScope);
    }
}
