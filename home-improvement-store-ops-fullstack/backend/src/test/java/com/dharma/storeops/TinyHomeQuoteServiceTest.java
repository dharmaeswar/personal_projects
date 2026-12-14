package com.dharma.storeops;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.storeops.tinyhomes.TinyHomeQuoteService;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class TinyHomeQuoteServiceTest {
    private final TinyHomeQuoteService service = new TinyHomeQuoteService();

    @Test
    void baseModelQuoteIncludesMinimumDelivery() {
        var q = service.quote("studio-240", List.of(), "trailer", 10);
        assertEquals(new BigDecimal("68500.00"), q.subtotal());
        assertEquals(new BigDecimal("750.00"), q.deliveryEstimate());
        assertEquals(new BigDecimal("69250.00"), q.total());
    }

    @Test
    void optionsArePricedCentExact() {
        var q = service.quote("loft-320", List.of("deck", "loft-stairs"), "permanent", 200);
        assertEquals(new BigDecimal("89175.75"), q.subtotal());
        assertEquals(new BigDecimal("900.00"), q.deliveryEstimate());
        assertEquals(new BigDecimal("90075.75"), q.total());
    }

    @Test
    void deckRequiresPermanentFoundation() {
        var e = assertThrows(IllegalArgumentException.class,
                () -> service.quote("studio-240", List.of("deck"), "trailer", 0));
        assertTrue(e.getMessage().contains("permanent"));
    }

    @Test
    void unknownModelAndOptionAreRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> service.quote("nope", List.of(), "trailer", 0));
        assertThrows(IllegalArgumentException.class,
                () -> service.quote("studio-240", List.of("nope"), "trailer", 0));
    }

    @Test
    void duplicateOptionsAreRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> service.quote("studio-240",
                        List.of("solar-package", "solar-package"), "trailer", 0));
    }

    @Test
    void invalidFoundationAndDistanceAreRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> service.quote("studio-240", List.of(), "floating", 0));
        assertThrows(IllegalArgumentException.class,
                () -> service.quote("studio-240", List.of(), "trailer", -1));
    }

    @Test
    void warningsFlagLargeTrailerAndSolarWithoutInsulation() {
        var q = service.quote("family-400", List.of("solar-package"), "trailer", 0);
        assertEquals(2, q.warnings().size());
    }

    @Test
    void noWarningsForCleanConfiguration() {
        var q = service.quote("loft-320",
                List.of("solar-package", "winter-insulation"), "permanent", 50);
        assertTrue(q.warnings().isEmpty());
    }
}
