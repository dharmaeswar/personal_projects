package com.dharma.banking.switching;

/**
 * Network routing for the transaction switch: given a card number, decide which
 * payment network the authorization should be routed to. This is the routing
 * step a modernized transaction switch performs before an authorization reaches
 * an issuer — the card's BIN (bank identification number, the leading digits)
 * names the network. Routing is pure and side-effect free so it is unit-tested
 * on its own; {@link com.dharma.banking.service.PaymentService} applies the
 * decision (unknown networks are declined, never routed).
 *
 * <p>BIN ranges used here are the public ones: Mastercard 51-55 and 2221-2720,
 * Visa 4, American Express 34 and 37. A request with no card number is a
 * local, account-level authorization (the pre-existing behaviour) and routes
 * to {@code LOCAL}.</p>
 *
 * <p>Card numbers are never logged or stored in full: only the masked form
 * (last four digits) is kept, and routing reads only the leading digits.</p>
 */
public final class SwitchRouter {

    public enum Network { MASTERCARD, VISA, AMEX, LOCAL, UNKNOWN }

    private SwitchRouter() {
    }

    /**
     * Route a card number to its network. {@code null} or blank means no card
     * was presented, which routes to LOCAL.
     *
     * @throws IllegalArgumentException if a card number is present but is not
     *         13-19 digits
     */
    public static Network route(String cardNumber) {
        if (cardNumber == null || cardNumber.isBlank()) {
            return Network.LOCAL;
        }
        String pan = cardNumber.trim();
        if (!pan.matches("\\d{13,19}")) {
            throw new IllegalArgumentException("cardNumber must be 13-19 digits");
        }
        if (pan.startsWith("4")) {
            return Network.VISA;
        }
        if (pan.startsWith("34") || pan.startsWith("37")) {
            return Network.AMEX;
        }
        int firstTwo = Integer.parseInt(pan.substring(0, 2));
        if (firstTwo >= 51 && firstTwo <= 55) {
            return Network.MASTERCARD;
        }
        int firstFour = Integer.parseInt(pan.substring(0, 4));
        if (firstFour >= 2221 && firstFour <= 2720) {
            return Network.MASTERCARD;
        }
        return Network.UNKNOWN;
    }

    /** Masked form of a card number: only the last four digits are shown. */
    public static String maskPan(String cardNumber) {
        if (cardNumber == null || cardNumber.isBlank()) {
            return null;
        }
        String pan = cardNumber.trim();
        return "**** **** **** " + pan.substring(pan.length() - 4);
    }
}
