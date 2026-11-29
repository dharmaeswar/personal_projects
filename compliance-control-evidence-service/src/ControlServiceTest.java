package cces;

import java.math.BigDecimal;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/**
 * Plain-JDK tests (run with `java -ea`). Every expected value below was
 * hand-computed from the seeded CSVs, not copied from a program run:
 * AAPL day VWAP = 2001225 / 13310 = 150.354997, so E07 at 152 is 1.09%
 * away (pass) and E08 at 180 is 19.72% away (MARKING_CLOSE alert).
 */
public final class ControlServiceTest {
    private static int passed = 0;

    private static void check(boolean cond, String label) {
        if (!cond) throw new AssertionError("FAIL: " + label);
        passed++;
        System.out.println("ok - " + label);
    }

    public static void main(String[] args) throws Exception {
        // --- unit: VWAP on the batch file alone ---
        List<TradeEvent> batch = Main.load(Path.of("data/events_batch.csv"));
        check(batch.size() == 10, "batch has 10 events");
        BigDecimal vwapBatch = ControlChecks.vwap(batch, "AAPL");
        // (500*151 + 500*151.5 + 100*152 + 100*180 + 12000*150) / 13200 = 1984450 / 13200
        check(vwapBatch.compareTo(new BigDecimal("150.337121")) == 0,
                "batch AAPL VWAP is 150.337121, got " + vwapBatch);

        // --- unit: entitlements ---
        Entitlements ent = new Entitlements();
        TradeEvent deniedSymbol = TradeEvent.parse("E06,TRADE,-,ACC-003,TRD-3,TSLA,BUY,100,250.00,43000");
        check(ent.denialReason(deniedSymbol) != null
                        && ent.denialReason(deniedSymbol).contains("SYMBOL_NOT_ENTITLED"),
                "TRD-3 is denied TSLA (not entitled)");
        TradeEvent allowed = TradeEvent.parse("E05,TRADE,-,ACC-003,TRD-1,MSFT,BUY,20000,300.00,42000");
        check(ent.denialReason(allowed) == null, "TRD-1 is entitled for MSFT up to $10M");

        // --- unit: queue partitioning is stable per account ---
        EventQueue q = new EventQueue();
        check(EventQueue.partitionFor("ACC-001") == EventQueue.partitionFor("ACC-001"),
                "same account always maps to the same partition");
        long off0 = q.publish(batch.get(0));
        long off1 = q.publish(batch.get(1));
        check(q.size() == 2 && off0 == 0, "queue offsets start at 0 and grow");

        // --- end to end: batch + stream as one business day ---
        ControlService service = new ControlService();
        service.submitAll(batch);
        service.submitAll(Main.load(Path.of("data/events_stream.csv")));
        service.processAll();

        Map<String, Object> r = service.report();
        check((int) r.get("events") == 15, "15 events processed");
        check((int) r.get("pass") == 7, "7 pass (E01 E03 E07 E10 S01 S03 S05)");
        check((int) r.get("alerts") == 6, "6 alerts");
        check((int) r.get("denied") == 2, "2 denied (E06 E09)");
        check((int) r.get("evidenceRecords") == 15, "15 evidence records, one per event");
        check((boolean) r.get("ledgerVerified"), "evidence hash chain verifies");
        @SuppressWarnings("unchecked")
        Map<String, Integer> byRule = (Map<String, Integer>) r.get("alertsByRule");
        check(byRule.getOrDefault("WASH_TRADE", 0) == 2, "2 wash-trade alerts (E04, S02)");
        check(byRule.getOrDefault("SPOOFING", 0) == 2, "2 spoofing alerts (E02, S04)");
        check(byRule.getOrDefault("NOTIONAL_LIMIT", 0) == 1, "1 notional-limit alert (E05, $6,000,000)");
        check(byRule.getOrDefault("MARKING_CLOSE", 0) == 1, "1 marking-the-close alert (E08, $180 vs VWAP 150.35)");

        // Per-event decisions, by event id.
        Map<String, String> decision = new java.util.HashMap<>();
        for (EvidenceLedger.Entry e : service.ledger().entries()) decision.put(e.eventId(), e.decision());
        check(decision.get("E02").equals("ALERT"), "E02 spoofing: 12,000 order cancelled 30s later");
        check(decision.get("E04").equals("ALERT"), "E04 wash: sells the 500 bought in E03");
        check(decision.get("E03").equals("PASS"), "E03 pass: buy side of the wash pair does not alert");
        check(decision.get("E05").equals("ALERT"), "E05 notional: 20,000 x $300 = $6,000,000 over $5,000,000");
        check(decision.get("E06").equals("DENIED"), "E06 denied: TRD-3 not entitled for TSLA");
        check(decision.get("E07").equals("PASS"), "E07 pass: $152 is 1.09% from VWAP, inside 2%");
        check(decision.get("E08").equals("ALERT"), "E08 marking the close: $180 is 19.72% from VWAP");
        check(decision.get("E09").equals("DENIED"), "E09 denied: TRD-2 not entitled for MSFT");
        check(decision.get("E10").equals("PASS"), "E10 pass: sell with no matching buy trade");
        check(decision.get("S02").equals("ALERT"), "S02 wash: sells the 50 bought in S01");
        check(decision.get("S04").equals("ALERT"), "S04 spoofing: 15,000 order cancelled 45s later");
        check(decision.get("S05").equals("PASS"), "S05 pass: small ordinary trade");

        // --- REST wiring check: the server binds on an ephemeral port ---
        // (A live HTTP round-trip is not run here: this sandbox blocks
        // loopback TCP for the assistant, so no client can connect. The
        // handlers are exercised through ControlService directly above,
        // and RestApi.main-style use is documented in the README.)
        ControlService apiService = new ControlService();
        RestApi api = new RestApi(apiService, 0);
        api.start();
        try {
            check(api.port() > 0, "REST API binds on an ephemeral port (port " + api.port() + ")");
        } finally {
            api.stop();
        }

        System.out.println("ALL " + passed + " CHECKS PASSED");
    }
}
