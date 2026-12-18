package com.dharma.mortgage;

import static org.junit.jupiter.api.Assertions.*;
import com.dharma.mortgage.service.PropertyListingService;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class PropertyListingServiceTest {
    private final PropertyListingService svc = new PropertyListingService();

    @Test void createAndSearchByCityAndPrice() {
        svc.create("Lewisville", "TX", 3, new BigDecimal("350000"));
        svc.create("Lewisville", "TX", 4, new BigDecimal("520000"));
        svc.create("Dallas", "TX", 3, new BigDecimal("300000"));
        assertEquals(1, svc.search("lewisville", new BigDecimal("400000")).size());
        assertEquals(3, svc.search(null, null).size());
        assertEquals("300000.00", svc.search(null, null).get(0).askingPrice().toPlainString());
    }
    @Test void offerMovesUnderOfferAndFlagsLow() {
        var l = svc.create("Lewisville", "TX", 3, new BigDecimal("400000"));
        var low = svc.makeOffer(l.id(), new BigDecimal("300000"));
        assertTrue(low.lowOffer());
        assertEquals(PropertyListingService.Status.UNDER_OFFER, low.listing().status());
        var good = svc.makeOffer(l.id(), new BigDecimal("390000"));
        assertFalse(good.lowOffer());
        assertEquals("390000.00", good.listing().bestOffer().toPlainString());
    }
    @Test void bestOfferNeverDecreases() {
        var l = svc.create("Lewisville", "TX", 3, new BigDecimal("400000"));
        svc.makeOffer(l.id(), new BigDecimal("390000"));
        var r = svc.makeOffer(l.id(), new BigDecimal("380000"));
        assertEquals("390000.00", r.listing().bestOffer().toPlainString());
    }
    @Test void soldRequiresUnderOfferAndBlocksOffers() {
        var l = svc.create("Lewisville", "TX", 3, new BigDecimal("400000"));
        assertThrows(IllegalStateException.class, () -> svc.markSold(l.id()));
        svc.makeOffer(l.id(), new BigDecimal("395000"));
        assertEquals(PropertyListingService.Status.SOLD, svc.markSold(l.id()).status());
        assertThrows(IllegalStateException.class,
                () -> svc.makeOffer(l.id(), new BigDecimal("400000")));
    }
    @Test void validationRejectsBadInput() {
        assertThrows(IllegalArgumentException.class,
                () -> svc.create("", "TX", 3, new BigDecimal("1")));
        assertThrows(IllegalArgumentException.class,
                () -> svc.create("Lewisville", "TX", 3, BigDecimal.ZERO));
        assertThrows(IllegalArgumentException.class, () -> svc.makeOffer("nope", BigDecimal.ONE));
    }
}
