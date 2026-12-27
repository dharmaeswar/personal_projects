package com.dharma.banking.commerce;

import org.junit.jupiter.api.Test;
import java.math.BigDecimal;
import static org.junit.jupiter.api.Assertions.*;

class CommerceCatalogServiceTest {
    private CommerceCatalogService svc() {
        CommerceCatalogService s = new CommerceCatalogService();
        s.addProduct("TICKET-1", "Park Ticket", new BigDecimal("120.00"), 10);
        s.addProduct("HOTEL-1", "Room Night", new BigDecimal("250.50"), 2);
        s.addProduct("SOLD-OUT", "Pass", new BigDecimal("99.00"), 0);
        return s;
    }
    @Test void quoteComputesTaxAndTotal() {
        var q = svc().quote("TICKET-1", 2, new BigDecimal("0.065"));
        assertEquals(new BigDecimal("240.00"), q.subtotal());
        assertEquals(new BigDecimal("15.60"), q.tax());
        assertEquals(new BigDecimal("255.60"), q.total());
    }
    @Test void reserveDecrementsInventory() {
        var s = svc(); s.reserve("TICKET-1", 3, null);
        assertEquals(7, s.get("TICKET-1").inventory());
    }
    @Test void reserveBeyondInventoryRejectedAndCounted() {
        var s = svc();
        assertThrows(IllegalStateException.class, () -> s.reserve("HOTEL-1", 3, null));
        assertEquals(1L, s.metrics().get("rejectedReservations"));
        assertEquals(2, s.get("HOTEL-1").inventory());
    }
    @Test void idempotentReserveDoesNotDoubleDecrement() {
        var s = svc();
        var a = s.reserve("TICKET-1", 2, "key-1");
        var b = s.reserve("TICKET-1", 2, "key-1");
        assertEquals(a.id(), b.id());
        assertEquals(8, s.get("TICKET-1").inventory());
    }
    @Test void releaseRestoresInventoryOnce() {
        var s = svc(); var r = s.reserve("HOTEL-1", 1, null);
        s.release(r.id()); s.release(r.id());
        assertEquals(2, s.get("HOTEL-1").inventory());
    }
    @Test void listAvailableExcludesSoldOutSorted() {
        var list = svc().listAvailable();
        assertEquals(2, list.size());
        assertEquals("HOTEL-1", list.get(0).sku());
    }
    @Test void unknownSkuAndBadQuantityThrow() {
        var s = svc();
        assertThrows(IllegalArgumentException.class, () -> s.quote("NOPE", 1, BigDecimal.ZERO));
        assertThrows(IllegalArgumentException.class, () -> s.reserve("TICKET-1", 0, null));
    }
    @Test void metricsTrackQuotesAndReservations() {
        var s = svc(); s.quote("TICKET-1", 1, BigDecimal.ZERO); s.reserve("TICKET-1", 1, null);
        assertEquals(1L, s.metrics().get("quotes"));
        assertEquals(1L, s.metrics().get("reservations"));
        assertEquals(3L, s.metrics().get("products"));
    }
    @Test void invalidProductRejected() {
        assertThrows(IllegalArgumentException.class,
            () -> svc().addProduct("", "x", BigDecimal.ONE, 1));
    }
    @Test void priceRoundedToCents() {
        var s = new CommerceCatalogService();
        assertEquals(new BigDecimal("10.01"),
            s.addProduct("A", "a", new BigDecimal("10.005"), 1).price());
    }
}
