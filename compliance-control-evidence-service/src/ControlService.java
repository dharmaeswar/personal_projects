package cces;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The service: publish events to the queue, then process them in order —
 * entitlement check first, then control checks, every decision written
 * to the evidence ledger. Mirrors the event-driven, microservice shape
 * of a compliance-technology platform without a real broker or database.
 */
public final class ControlService {
    private final EventQueue queue = new EventQueue();
    private final Entitlements entitlements = new Entitlements();
    private final EvidenceLedger ledger = new EvidenceLedger();
    private final List<TradeEvent> day = new ArrayList<>();

    public void submit(TradeEvent event) {
        queue.publish(event);
        day.add(event);
    }

    public void submitAll(List<TradeEvent> events) {
        for (TradeEvent e : events) submit(e);
    }

    /** Process every queued event once, in publish order. */
    public void processAll() {
        for (TradeEvent e : queue.drainAll()) {
            String denial = entitlements.denialReason(e);
            if (denial != null) {
                ledger.append(e.eventId, "DENIED", "ENTITLEMENT", denial);
                continue;
            }
            List<String> fired = ControlChecks.checkAll(day, e);
            if (fired.isEmpty()) {
                ledger.append(e.eventId, "PASS", "NONE", "no control fired");
            } else {
                ledger.append(e.eventId, "ALERT", String.join(",", fired),
                        "control fired: " + String.join(",", fired));
            }
        }
    }

    public EvidenceLedger ledger() {
        return ledger;
    }

    public EventQueue queue() {
        return queue;
    }

    /** Daily supervision summary for the control report. */
    public Map<String, Object> report() {
        Map<String, Object> out = new LinkedHashMap<>();
        int pass = 0, alerts = 0, denied = 0;
        Map<String, Integer> byRule = new LinkedHashMap<>();
        for (EvidenceLedger.Entry e : ledger.entries()) {
            switch (e.decision()) {
                case "PASS" -> pass++;
                case "DENIED" -> denied++;
                case "ALERT" -> {
                    alerts++;
                    for (String r : e.rule().split(",")) byRule.merge(r, 1, Integer::sum);
                }
            }
        }
        out.put("events", day.size());
        out.put("pass", pass);
        out.put("alerts", alerts);
        out.put("denied", denied);
        out.put("alertsByRule", byRule);
        out.put("evidenceRecords", ledger.size());
        out.put("ledgerVerified", ledger.verify());
        return out;
    }

    public String reportText() {
        Map<String, Object> r = report();
        StringBuilder sb = new StringBuilder();
        sb.append("events=").append(r.get("events")).append('\n');
        sb.append("pass=").append(r.get("pass")).append('\n');
        sb.append("alerts=").append(r.get("alerts")).append('\n');
        sb.append("denied=").append(r.get("denied")).append('\n');
        sb.append("alertsByRule=").append(r.get("alertsByRule")).append('\n');
        sb.append("evidenceRecords=").append(r.get("evidenceRecords")).append('\n');
        sb.append("ledgerVerified=").append(r.get("ledgerVerified")).append('\n');
        return sb.toString();
    }
}
