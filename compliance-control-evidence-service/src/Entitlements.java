package cces;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;

/**
 * Entitlement controls: which symbols a trader may trade and the largest
 * single-event notional they may submit. An event that fails entitlement
 * is denied before any control check runs, and the denial itself is
 * written to the evidence ledger.
 */
public final class Entitlements {
    private final Map<String, Set<String>> allowedSymbols = new HashMap<>();
    private final Map<String, BigDecimal> maxNotional = new HashMap<>();

    public Entitlements() {
        allowedSymbols.put("TRD-1", Set.of("AAPL", "MSFT"));
        maxNotional.put("TRD-1", new BigDecimal("10000000"));
        allowedSymbols.put("TRD-2", Set.of("AAPL"));
        maxNotional.put("TRD-2", new BigDecimal("1000000"));
        allowedSymbols.put("TRD-3", Set.of("AAPL", "MSFT"));
        maxNotional.put("TRD-3", new BigDecimal("1000000"));
    }

    /** Null when entitled; otherwise the denial reason. */
    public String denialReason(TradeEvent e) {
        Set<String> allowed = allowedSymbols.get(e.trader);
        if (allowed == null) return "UNKNOWN_TRADER " + e.trader;
        if (!allowed.contains(e.symbol)) {
            return "SYMBOL_NOT_ENTITLED trader=" + e.trader + " symbol=" + e.symbol;
        }
        BigDecimal cap = maxNotional.get(e.trader);
        if (cap != null && e.notional().compareTo(cap) > 0) {
            return "NOTIONAL_OVER_ENTITLEMENT trader=" + e.trader + " notional=" + e.notional();
        }
        return null;
    }
}
