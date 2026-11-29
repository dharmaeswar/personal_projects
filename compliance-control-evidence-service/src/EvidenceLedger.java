package cces;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;

/**
 * Append-only audit-evidence ledger. Every event decision (PASS, ALERT or
 * DENIED) gets one record chained to the previous record's hash, so any
 * later edit to an earlier record breaks verification — the traceability
 * and evidencing a regulator or internal audit would ask for.
 */
public final class EvidenceLedger {
    public record Entry(int seq, String eventId, String decision, String rule,
                        String reason, String prevHash, String hash) {
        @Override
        public String toString() {
            return seq + "|" + eventId + "|" + decision + "|" + rule + "|" + reason
                    + "|prev=" + shortHash(prevHash) + "|hash=" + shortHash(hash);
        }

        private static String shortHash(String h) {
            return h.substring(0, Math.min(8, h.length()));
        }
    }

    private final List<Entry> entries = new ArrayList<>();
    private String lastHash = "GENESIS";

    public Entry append(String eventId, String decision, String rule, String reason) {
        int seq = entries.size() + 1;
        String hash = hash(lastHash + "|" + seq + "|" + eventId + "|" + decision + "|" + rule + "|" + reason);
        Entry entry = new Entry(seq, eventId, decision, rule, reason, lastHash, hash);
        entries.add(entry);
        lastHash = hash;
        return entry;
    }

    /** Recompute every hash from GENESIS; false means the ledger was tampered with. */
    public boolean verify() {
        String prev = "GENESIS";
        for (Entry e : entries) {
            String expect = hash(prev + "|" + e.seq() + "|" + e.eventId() + "|" + e.decision()
                    + "|" + e.rule() + "|" + e.reason());
            if (!expect.equals(e.hash()) || !e.prevHash().equals(prev)) return false;
            prev = e.hash();
        }
        return true;
    }

    public List<Entry> entries() {
        return new ArrayList<>(entries);
    }

    public int size() {
        return entries.size();
    }

    private static String hash(String input) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(md.digest(input.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }
}
