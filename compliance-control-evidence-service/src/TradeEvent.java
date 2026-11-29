package cces;

import java.math.BigDecimal;

/** One supervision / trade event on the compliance feed. */
public final class TradeEvent {
    public final String eventId;
    public final String type;      // ORDER_NEW, ORDER_CANCEL, TRADE
    public final String orderId;   // "-" for TRADE rows
    public final String account;
    public final String trader;
    public final String symbol;
    public final String side;      // BUY / SELL
    public final long qty;
    public final BigDecimal price;
    public final long ts;          // epoch seconds, single business day

    public TradeEvent(String eventId, String type, String orderId, String account,
                      String trader, String symbol, String side, long qty,
                      BigDecimal price, long ts) {
        this.eventId = eventId;
        this.type = type;
        this.orderId = orderId;
        this.account = account;
        this.trader = trader;
        this.symbol = symbol;
        this.side = side;
        this.qty = qty;
        this.price = price;
        this.ts = ts;
    }

    /** Parse one CSV row: eventId,type,orderId,account,trader,symbol,side,qty,price,ts */
    public static TradeEvent parse(String line) {
        String[] f = line.split(",", -1);
        if (f.length != 10) throw new IllegalArgumentException("bad row: " + line);
        return new TradeEvent(f[0].trim(), f[1].trim(), f[2].trim(), f[3].trim(),
                f[4].trim(), f[5].trim(), f[6].trim(), Long.parseLong(f[7].trim()),
                new BigDecimal(f[8].trim()), Long.parseLong(f[9].trim()));
    }

    public BigDecimal notional() {
        return price.multiply(BigDecimal.valueOf(qty));
    }

    @Override
    public String toString() {
        return eventId + "|" + type + "|" + account + "|" + trader + "|" + symbol
                + "|" + side + "|" + qty + "@" + price + "|" + ts;
    }
}
