package com.dharma.banking.hr;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class HrServiceRequestServiceTest {
    @Test void lifecycleAndAudit() {
        var s = new HrServiceRequestService();
        var r = s.create("EMP-1", "BENEFITS", 0, 48, "k1");
        r = s.advance(r.id(), HrServiceRequestService.Status.IN_PROGRESS);
        r = s.advance(r.id(), HrServiceRequestService.Status.RESOLVED);
        assertEquals(3, r.events().size());
    }
    @Test void idempotentIntake() {
        var s = new HrServiceRequestService();
        var a = s.create("EMP-1", "PAYROLL", 0, 24, "dup");
        var b = s.create("EMP-1", "PAYROLL", 0, 24, "dup");
        assertEquals(a.id(), b.id());
    }
    @Test void illegalTransitionRejected() {
        var s = new HrServiceRequestService();
        var r = s.create("EMP-2", "ONBOARDING", 0, 72, null);
        assertThrows(IllegalStateException.class,
            () -> s.advance(r.id(), HrServiceRequestService.Status.CLOSED));
    }
    @Test void slaBreachOnlyWhileOpen() {
        var s = new HrServiceRequestService();
        var r = s.create("EMP-3", "BENEFITS", 0, 24, null);
        assertTrue(s.slaBreached(r.id(), 25));
        s.advance(r.id(), HrServiceRequestService.Status.IN_PROGRESS);
        s.advance(r.id(), HrServiceRequestService.Status.RESOLVED);
        assertFalse(s.slaBreached(r.id(), 100));
    }
    @Test void validationAndCategoryFilter() {
        var s = new HrServiceRequestService();
        assertThrows(IllegalArgumentException.class, () -> s.create("", "X", 0, 1, null));
        s.create("EMP-4", "BENEFITS", 0, 24, null);
        s.create("EMP-5", "PAYROLL", 0, 24, null);
        assertEquals(1, s.openByCategory("BENEFITS").size());
    }
}
