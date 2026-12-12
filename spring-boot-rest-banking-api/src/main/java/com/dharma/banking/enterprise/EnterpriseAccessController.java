package com.dharma.banking.enterprise;

import java.util.List;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * Guarded enterprise endpoint shape: the caller presents a principal header,
 * a bearer token and a correlation id; the guard decides before any business
 * logic would run. See {@link ServiceRequestGuard} for what this does and
 * does not claim about Kerberos / OAuth2 / SPNEGO.
 */
@RestController
@RequestMapping("/api/enterprise")
public class EnterpriseAccessController {

    private final EnterpriseAccessService service;

    public EnterpriseAccessController(EnterpriseAccessService service) {
        this.service = service;
    }

    @PostMapping("/access-check")
    public ResponseEntity<ServiceRequestGuard.Decision> accessCheck(
            @RequestHeader(value = "X-Principal", required = false) String principal,
            @RequestHeader(value = "Authorization", required = false) String authorization,
            @RequestHeader(value = "X-Correlation-Id", required = false) String correlationId,
            @RequestParam(defaultValue = "accounts.read") String requiredScope) {
        ServiceRequestGuard.Decision decision =
                service.check(principal, authorization, correlationId, requiredScope);
        return ResponseEntity.status(decision.httpStatus()).body(decision);
    }

    @GetMapping("/access-events")
    public List<EnterpriseAccessService.AccessEvent> accessEvents() {
        return service.events();
    }
}
