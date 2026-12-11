package com.dharma.banking.legal;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Legal contract operations for a Legal Technology platform. Rules are
 * enforced here, not in the controller:
 * <ul>
 *   <li>Workflow automation: a contract starts DRAFT and moves only along
 *       DRAFT -&gt; IN_REVIEW -&gt; APPROVED -&gt; EXECUTED; TERMINATED is
 *       allowed from APPROVED or EXECUTED only. Any other move is rejected.</li>
 *   <li>Idempotent intake: a repeated idempotency key replays the original
 *       contract instead of creating a duplicate matter.</li>
 *   <li>Contract intelligence/search: clause search ranks clauses by
 *       term frequency over the query terms (a local, deterministic stand-in
 *       for the embeddings / RAG retrieval a production Legal AI service
 *       would use; no LLM or embedding model is called).</li>
 *   <li>Anomaly detection: a contract missing a required clause family
 *       (confidentiality, termination, governing law, liability) is flagged
 *       by name so a reviewer can act before approval.</li>
 *   <li>Every state change writes an append-only audit event in the same
 *       step, so a downstream consumer can never miss it.</li>
 * </ul>
 * Logs never include clause text or matter references.
 */
@Service
public class LegalContractService {
    private static final Logger log = LoggerFactory.getLogger(LegalContractService.class);

    /** Required clause families, matched against clause headings (lowercase). */
    static final List<String> REQUIRED_CLAUSE_FAMILIES =
            List.of("confidentiality", "termination", "governing law", "liability");

    private static final Set<String> STOPWORDS = Set.of(
            "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "is", "are", "with");

    private final Map<String, LegalContract> contracts = new ConcurrentHashMap<>();
    private final Map<String, LegalContractResponse> idempotentResults = new ConcurrentHashMap<>();
    private final Map<String, List<LegalContract.Event>> eventLog = new ConcurrentHashMap<>();

    /** One ranked clause-search hit: where it matched and how strongly. */
    public record ClauseHit(String contractId, String matterReference, String heading,
                            int score, List<String> matchedTerms) {
    }

    /** Anomaly report for one contract: required clause families not present. */
    public record AnomalyReport(String contractId, List<String> missingClauseFamilies,
                                boolean complete) {
    }

    public LegalContractResponse createContract(CreateLegalContractRequest request) {
        String key = request.getIdempotencyKey();
        if (key != null && !key.isBlank() && idempotentResults.containsKey(key)) {
            return idempotentResults.get(key);
        }
        List<LegalContract.Clause> clauses = request.getClauses().stream()
                .map(c -> new LegalContract.Clause(c.getHeading(), c.getText()))
                .toList();
        LegalContract contract = new LegalContract(
                request.getMatterReference(), request.getTitle(), clauses);
        contracts.put(contract.getId(), contract);
        recordEvent(contract, "CONTRACT_CREATED",
                "Contract created with " + clauses.size() + " clauses");
        LegalContractResponse response = new LegalContractResponse(contract);
        if (key != null && !key.isBlank()) {
            idempotentResults.put(key, response);
        }
        log.info("Legal contract created status={} clauses={}", contract.getStatus(), clauses.size());
        return response;
    }

    public LegalContractResponse getContract(String id) {
        return new LegalContractResponse(requireContract(id));
    }

    public List<LegalContractResponse> listContracts(String status) {
        return contracts.values().stream()
                .filter(contract -> status == null || status.isBlank()
                        || contract.getStatus().name().equalsIgnoreCase(status))
                .map(LegalContractResponse::new)
                .toList();
    }

    public LegalContractResponse advanceContract(String id, LegalContract.Status target) {
        LegalContract contract = requireContract(id);
        synchronized (contract) {
            if (!isLegalMove(contract.getStatus(), target)) {
                throw new IllegalArgumentException(
                        "Cannot move contract from " + contract.getStatus() + " to " + target);
            }
            contract.advanceTo(target);
        }
        recordEvent(contract, "CONTRACT_" + target.name(), "Contract moved to " + target.name());
        log.info("Legal contract advanced status={}", target);
        return new LegalContractResponse(contract);
    }

    /**
     * Ranks clauses across all contracts by how often the query terms occur
     * in heading + text. Heading matches count double. Deterministic and
     * local: the retrieval half a RAG answer would cite, with no model call.
     */
    public List<ClauseHit> searchClauses(String query, int limit) {
        List<String> terms = tokenize(query);
        if (terms.isEmpty()) {
            throw new IllegalArgumentException("query must contain at least one searchable term");
        }
        int cappedLimit = Math.max(1, Math.min(limit, 50));
        List<ClauseHit> hits = new ArrayList<>();
        for (LegalContract contract : contracts.values()) {
            for (LegalContract.Clause clause : contract.getClauses()) {
                List<String> headingTokens = tokenize(clause.heading());
                List<String> textTokens = tokenize(clause.text());
                int score = 0;
                List<String> matched = new ArrayList<>();
                for (String term : terms) {
                    int inHeading = countOccurrences(headingTokens, term);
                    int inText = countOccurrences(textTokens, term);
                    if (inHeading + inText > 0) {
                        matched.add(term);
                        score += 2 * inHeading + inText;
                    }
                }
                if (score > 0) {
                    hits.add(new ClauseHit(contract.getId(), contract.getMatterReference(),
                            clause.heading(), score, List.copyOf(matched)));
                }
            }
        }
        hits.sort(Comparator.comparingInt(ClauseHit::score).reversed()
                .thenComparing(ClauseHit::heading));
        return hits.stream().limit(cappedLimit).toList();
    }

    /** Flags required clause families absent from the contract's headings. */
    public AnomalyReport anomaliesFor(String id) {
        LegalContract contract = requireContract(id);
        List<String> headings = contract.getClauses().stream()
                .map(clause -> clause.heading().toLowerCase(Locale.ROOT))
                .toList();
        List<String> missing = REQUIRED_CLAUSE_FAMILIES.stream()
                .filter(family -> headings.stream().noneMatch(h -> h.contains(family)))
                .toList();
        return new AnomalyReport(id, missing, missing.isEmpty());
    }

    public List<LegalContract.Event> eventsFor(String id) {
        requireContract(id);
        return List.copyOf(eventLog.getOrDefault(id, List.of()));
    }

    private boolean isLegalMove(LegalContract.Status from, LegalContract.Status to) {
        return switch (from) {
            case DRAFT -> to == LegalContract.Status.IN_REVIEW;
            case IN_REVIEW -> to == LegalContract.Status.APPROVED;
            case APPROVED -> to == LegalContract.Status.EXECUTED || to == LegalContract.Status.TERMINATED;
            case EXECUTED -> to == LegalContract.Status.TERMINATED;
            case TERMINATED -> false;
        };
    }

    private List<String> tokenize(String text) {
        if (text == null) {
            return List.of();
        }
        List<String> tokens = new ArrayList<>();
        for (String token : text.toLowerCase(Locale.ROOT).split("[^a-z0-9]+")) {
            if (!token.isBlank() && !STOPWORDS.contains(token)) {
                tokens.add(token);
            }
        }
        return tokens;
    }

    private int countOccurrences(List<String> tokens, String term) {
        int count = 0;
        for (String token : tokens) {
            if (token.equals(term)) {
                count++;
            }
        }
        return count;
    }

    private void recordEvent(LegalContract contract, String type, String summary) {
        eventLog.computeIfAbsent(contract.getId(), key -> new ArrayList<>())
                .add(new LegalContract.Event(type, contract.getId(), summary));
    }

    private LegalContract requireContract(String id) {
        LegalContract contract = contracts.get(id);
        if (contract == null) {
            throw new LegalContractNotFoundException(id);
        }
        return contract;
    }
}
