package com.dharma.banking.switching;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class SwitchRouterTest {

    @Test
    void mastercardBinsRouteToMastercard() {
        assertEquals(SwitchRouter.Network.MASTERCARD, SwitchRouter.route("5111111111111111"));
        assertEquals(SwitchRouter.Network.MASTERCARD, SwitchRouter.route("5500005555555559"));
        assertEquals(SwitchRouter.Network.MASTERCARD, SwitchRouter.route("2221000000000009"));
        assertEquals(SwitchRouter.Network.MASTERCARD, SwitchRouter.route("2720999999999999"));
    }

    @Test
    void visaCardsRouteToVisa() {
        assertEquals(SwitchRouter.Network.VISA, SwitchRouter.route("4111111111111111"));
        assertEquals(SwitchRouter.Network.VISA, SwitchRouter.route("4222222222222"));
    }

    @Test
    void amexCardsRouteToAmex() {
        assertEquals(SwitchRouter.Network.AMEX, SwitchRouter.route("378282246310005"));
        assertEquals(SwitchRouter.Network.AMEX, SwitchRouter.route("340000000000009"));
    }

    @Test
    void unknownBinsRouteToUnknown() {
        assertEquals(SwitchRouter.Network.UNKNOWN, SwitchRouter.route("6011111111111117"));
        assertEquals(SwitchRouter.Network.UNKNOWN, SwitchRouter.route("3530111333300000"));
    }

    @Test
    void noCardRoutesToLocal() {
        assertEquals(SwitchRouter.Network.LOCAL, SwitchRouter.route(null));
        assertEquals(SwitchRouter.Network.LOCAL, SwitchRouter.route(""));
        assertEquals(SwitchRouter.Network.LOCAL, SwitchRouter.route("   "));
    }

    @Test
    void nonDigitOrShortCardIsRejected() {
        assertThrows(IllegalArgumentException.class, () -> SwitchRouter.route("4111-1111-1111-1111"));
        assertThrows(IllegalArgumentException.class, () -> SwitchRouter.route("411111"));
        assertThrows(IllegalArgumentException.class, () -> SwitchRouter.route("41111111111111111111"));
    }

    @Test
    void maskingShowsOnlyTheLastFourDigits() {
        assertEquals("**** **** **** 1111", SwitchRouter.maskPan("5111111111111111"));
        assertEquals("**** **** **** 0005", SwitchRouter.maskPan("378282246310005"));
    }

    @Test
    void maskingAnAbsentCardIsNull() {
        assertNull(SwitchRouter.maskPan(null));
        assertNull(SwitchRouter.maskPan(""));
    }
}
