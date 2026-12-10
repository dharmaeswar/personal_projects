package com.dharma.telecom.order;

import com.dharma.telecom.order.service.OAuthScopeGuard;
import com.dharma.telecom.order.service.PricingService;
import org.junit.jupiter.api.Test;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class PricingAndScopeTest {
    private final PricingService pricing = new PricingService(Map.of(
            "BIZ-UNLTD", new BigDecimal("45.00"), "FIBER-1G", new BigDecimal("80.00")));
    @Test void quoteWithoutPromotion() {
        var q = pricing.quote(List.of(new PricingService.Line("BIZ-UNLTD", 2)), null);
        assertEquals(new BigDecimal("90.00"), q.total()); assertNull(q.promotion());
    }
    @Test void save10Discount() {
        var q = pricing.quote(List.of(new PricingService.Line("FIBER-1G", 1)), "SAVE10");
        assertEquals(new BigDecimal("8.00"), q.discount()); assertEquals(new BigDecimal("72.00"), q.total());
    }
    @Test void save20NeedsThreshold() {
        assertEquals(new BigDecimal("80.00"), pricing.quote(List.of(new PricingService.Line("FIBER-1G",1)), "SAVE20").total());
        assertEquals(new BigDecimal("192.00"), pricing.quote(List.of(new PricingService.Line("FIBER-1G",3)), "SAVE20").total());
    }
    @Test void unknownPlanRejected() {
        assertThrows(IllegalArgumentException.class, () -> pricing.quote(List.of(new PricingService.Line("NOPE",1)), null));
    }
    @Test void unknownPromotionRejected() {
        assertThrows(IllegalArgumentException.class, () -> pricing.quote(List.of(new PricingService.Line("FIBER-1G",1)), "XXX"));
    }
    @Test void scopeGuardAllowsAndDenies() {
        var g = new OAuthScopeGuard();
        assertTrue(g.hasScope("Bearer orders:read orders:write", "orders:write"));
        assertFalse(g.hasScope("Bearer orders:read", "orders:write"));
        assertFalse(g.hasScope(null, "orders:read"));
        assertThrows(SecurityException.class, () -> g.requireScope("Bearer orders:read", "orders:write"));
    }
}
