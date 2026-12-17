package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.CreateSupportTicketRequest;
import com.dharma.mortgage.dto.SupportTicketResponse;
import com.dharma.mortgage.dto.SupportTicketSummaryResponse;
import com.dharma.mortgage.model.SupportTicket;
import com.dharma.mortgage.model.TicketCategory;
import com.dharma.mortgage.model.TicketPriority;
import com.dharma.mortgage.model.TicketStatus;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * AI-style ticket triage for the December 2026 UnitedHealth Group / Optum
 * Java Fullstack update: a deterministic keyword NLP classifier stands in
 * for an AI/ML or NLP pipeline so the API contract (category, priority,
 * confidence, matched terms) is testable offline with no model download.
 * It is <b>not</b> a trained model and makes no Azure or FHIR call.
 * Sensitive patterns (SSN-like, card-like, email, phone) are redacted
 * before storage, and logs carry only category and priority, never the
 * message text or member reference.
 */
@Service
public class SupportTicketService {
    private static final Logger log = LoggerFactory.getLogger(SupportTicketService.class);
    private static final Map<TicketCategory, List<String>> TERMS = Map.of(
            TicketCategory.BILLING, List.of("bill", "billing", "invoice", "charge", "refund", "premium"),
            TicketCategory.PAYMENT, List.of("payment", "paid", "autopay", "bank", "card declined"),
            TicketCategory.ACCOUNT_ACCESS, List.of("login", "password", "locked", "access", "sign in"),
            TicketCategory.TECHNICAL, List.of("error", "crash", "broken", "website", "app", "upload"));
    private static final Pattern SSN = Pattern.compile("\\b\\d{3}-\\d{2}-\\d{4}\\b");
    private static final Pattern CARD = Pattern.compile("\\b(?:\\d[ -]?){13,16}\\b");
    private static final Pattern EMAIL = Pattern.compile("[\\w.+-]+@[\\w-]+\\.[\\w.]+");
    private static final Pattern PHONE = Pattern.compile("\\b\\d{3}[-. ]\\d{3}[-. ]\\d{4}\\b");

    private final ConcurrentMap<String, SupportTicket> store = new ConcurrentHashMap<>();
    private final AtomicLong sequence = new AtomicLong(0);

    public SupportTicketResponse create(CreateSupportTicketRequest request) {
        String redacted = redact(request.getMessage());
        String lower = redacted.toLowerCase(Locale.ROOT);
        TicketCategory best = TicketCategory.OTHER;
        List<String> matched = new ArrayList<>();
        for (Map.Entry<TicketCategory, List<String>> entry : TERMS.entrySet()) {
            List<String> hits = entry.getValue().stream().filter(lower::contains).toList();
            if (hits.size() > matched.size()) {
                best = entry.getKey();
                matched = new ArrayList<>(hits);
            }
        }
        double confidence = matched.isEmpty() ? 0.25
                : Math.min(0.95, 0.55 + 0.15 * matched.size());
        SupportTicket ticket = new SupportTicket(request.getMemberRef(), redacted, best,
                priorityOf(lower), confidence, matched, sequence.incrementAndGet());
        store.put(ticket.getId(), ticket);
        log.info("Support ticket triaged category={} priority={}",
                ticket.getCategory(), ticket.getPriority());
        return new SupportTicketResponse(ticket);
    }

    public List<SupportTicketResponse> list(TicketStatus status) {
        return store.values().stream()
                .sorted(Comparator.comparingLong(SupportTicket::getSequence).reversed())
                .filter(t -> status == null || t.getStatus() == status)
                .map(SupportTicketResponse::new)
                .toList();
    }

    public SupportTicketResponse transition(String id, String action) {
        SupportTicket ticket = store.get(id);
        if (ticket == null) {
            throw new SupportTicketNotFoundException(id);
        }
        try {
            switch (action) {
                case "start" -> ticket.start();
                case "resolve" -> ticket.resolve();
                case "cancel" -> ticket.cancel();
                default -> throw new InvalidTicketStateException("Unknown action: " + action);
            }
        } catch (IllegalStateException ex) {
            throw new InvalidTicketStateException(ex.getMessage());
        }
        return new SupportTicketResponse(ticket);
    }

    public SupportTicketSummaryResponse summary() {
        Map<TicketCategory, Long> byCategory = zeroMap(TicketCategory.class);
        Map<TicketPriority, Long> byPriority = zeroMap(TicketPriority.class);
        Map<TicketStatus, Long> byStatus = zeroMap(TicketStatus.class);
        long open = 0;
        for (SupportTicket ticket : store.values()) {
            byCategory.merge(ticket.getCategory(), 1L, Long::sum);
            byPriority.merge(ticket.getPriority(), 1L, Long::sum);
            byStatus.merge(ticket.getStatus(), 1L, Long::sum);
            if (ticket.getStatus() == TicketStatus.OPEN) {
                open++;
            }
        }
        return new SupportTicketSummaryResponse(store.size(), open, byCategory, byPriority, byStatus);
    }

    static String redact(String text) {
        String out = SSN.matcher(text).replaceAll("[REDACTED-SSN]");
        out = EMAIL.matcher(out).replaceAll("[REDACTED-EMAIL]");
        out = PHONE.matcher(out).replaceAll("[REDACTED-PHONE]");
        return CARD.matcher(out).replaceAll("[REDACTED-CARD]");
    }

    private static TicketPriority priorityOf(String lower) {
        if (lower.contains("urgent") || lower.contains("emergency") || lower.contains("immediately")) {
            return TicketPriority.URGENT;
        }
        if (lower.contains("locked") || lower.contains("declined") || lower.contains("cannot access")) {
            return TicketPriority.HIGH;
        }
        if (lower.contains("question") || lower.contains("when")) {
            return TicketPriority.LOW;
        }
        return TicketPriority.MEDIUM;
    }

    private static <E extends Enum<E>> Map<E, Long> zeroMap(Class<E> type) {
        Map<E, Long> map = new EnumMap<>(type);
        for (E value : type.getEnumConstants()) {
            map.put(value, 0L);
        }
        return map;
    }
}
