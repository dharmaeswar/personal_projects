package cces;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;

/**
 * Market-abuse and supervision control checks over one business day of
 * events. Each check returns the rule name when it fires, else null.
 * Rules are fixed and deterministic; there is no ML scorer here.
 */
public final class ControlChecks {
    public static final long SPOOF_MIN_QTY = 10_000;
    public static final long SPOOF_CANCEL_WITHIN_SECONDS = 60;
    public static final BigDecimal NOTIONAL_LIMIT = new BigDecimal("5000000");
    public static final long CLOSE_WINDOW_START = 57_300; // 15:55, last 5 min of session
    public static final BigDecimal CLOSE_DEVIATION = new BigDecimal("0.02"); // 2% from VWAP

    private ControlChecks() {}

    /** WASH_TRADE: same account buys and sells the same symbol in matched size. Fires on the later trade only. */
    public static String washTrade(List<TradeEvent> day, TradeEvent e) {
        if (!e.type.equals("TRADE")) return null;
        String opposite = e.side.equals("BUY") ? "SELL" : "BUY";
        for (TradeEvent other : day) {
            if (other == e || !other.type.equals("TRADE")) continue;
            if (other.account.equals(e.account) && other.symbol.equals(e.symbol)
                    && other.side.equals(opposite) && other.qty == e.qty
                    && other.ts < e.ts) {
                return "WASH_TRADE";
            }
        }
        return null;
    }

    /** SPOOFING: a large order (>= 10,000) cancelled within 60s with no fill. Fires on the cancel. */
    public static String spoofing(List<TradeEvent> day, TradeEvent e) {
        if (!e.type.equals("ORDER_CANCEL")) return null;
        for (TradeEvent other : day) {
            if (!other.type.equals("ORDER_NEW") || !other.orderId.equals(e.orderId)) continue;
            if (other.qty < SPOOF_MIN_QTY) return null;
            if (e.ts - other.ts > SPOOF_CANCEL_WITHIN_SECONDS || e.ts < other.ts) return null;
            for (TradeEvent fill : day) {
                if (fill.type.equals("TRADE") && fill.orderId.equals(e.orderId)) return null;
            }
            return "SPOOFING";
        }
        return null;
    }

    /** NOTIONAL_LIMIT: a single trade over $5,000,000 notional. */
    public static String notionalLimit(TradeEvent e) {
        if (!e.type.equals("TRADE")) return null;
        return e.notional().compareTo(NOTIONAL_LIMIT) > 0 ? "NOTIONAL_LIMIT" : null;
    }

    /** MARKING_THE_CLOSE: a trade in the last 5 minutes priced >= 2% away from the day VWAP for its symbol. */
    public static String markingTheClose(List<TradeEvent> day, TradeEvent e) {
        if (!e.type.equals("TRADE") || e.ts < CLOSE_WINDOW_START) return null;
        BigDecimal vwap = vwap(day, e.symbol);
        if (vwap == null) return null;
        BigDecimal dev = e.price.subtract(vwap).abs()
                .divide(vwap, 6, RoundingMode.HALF_UP);
        return dev.compareTo(CLOSE_DEVIATION) >= 0 ? "MARKING_CLOSE" : null;
    }

    /** Day VWAP for a symbol across all TRADE events (all accounts). */
    public static BigDecimal vwap(List<TradeEvent> day, String symbol) {
        BigDecimal notional = BigDecimal.ZERO;
        long qty = 0;
        for (TradeEvent e : day) {
            if (e.type.equals("TRADE") && e.symbol.equals(symbol)) {
                notional = notional.add(e.notional());
                qty += e.qty;
            }
        }
        if (qty == 0) return null;
        return notional.divide(BigDecimal.valueOf(qty), 6, RoundingMode.HALF_UP);
    }

    /** All rules that fire for this event, in rule order. */
    public static List<String> checkAll(List<TradeEvent> day, TradeEvent e) {
        List<String> fired = new ArrayList<>();
        addIf(fired, washTrade(day, e));
        addIf(fired, spoofing(day, e));
        addIf(fired, notionalLimit(e));
        addIf(fired, markingTheClose(day, e));
        return fired;
    }

    private static void addIf(List<String> out, String rule) {
        if (rule != null) out.add(rule);
    }
}
