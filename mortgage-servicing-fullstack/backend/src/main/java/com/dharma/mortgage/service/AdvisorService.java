package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.AdvisorBookSummaryResponse;
import com.dharma.mortgage.dto.AdvisorClientResponse;
import com.dharma.mortgage.dto.CreateAdvisorClientRequest;
import com.dharma.mortgage.dto.RecordReviewRequest;
import com.dharma.mortgage.model.AdvisorClient;
import com.dharma.mortgage.model.RiskProfile;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * An advisor's client book: the clients one advisor serves, the assets
 * held across each client's accounts, and when each client was last
 * reviewed. Rules enforced here and not in the controller:
 * <ul>
 *   <li>A review is due when a client has never been reviewed or the last
 *       review is more than 365 days old.</li>
 *   <li>A review dated in the future is rejected, never stored.</li>
 *   <li>The book summary only counts the advisor asked for; an empty
 *       advisor filter counts the whole book.</li>
 * </ul>
 * Logging never includes client names or email addresses.
 */
@Service
public class AdvisorService {
    private static final Logger log = LoggerFactory.getLogger(AdvisorService.class);
    private final ConcurrentMap<String, AdvisorClient> store = new ConcurrentHashMap<>();

    public AdvisorClientResponse createClient(CreateAdvisorClientRequest request) {
        AdvisorClient client = new AdvisorClient(request.getAdvisorId(),
                request.getClientName(), request.getEmail(), request.getRiskProfile(),
                request.getTotalAssets(), request.getAccountCount());
        store.put(client.getId(), client);
        log.info("Advisor client created advisorId={}", request.getAdvisorId());
        return new AdvisorClientResponse(client);
    }

    public AdvisorClientResponse getClient(String id) {
        return new AdvisorClientResponse(requireClient(id));
    }

    public List<AdvisorClientResponse> listClients(String advisorId) {
        return store.values().stream()
                .filter(client -> advisorId == null
                        || advisorId.equals(client.getAdvisorId()))
                .map(AdvisorClientResponse::new)
                .toList();
    }

    public AdvisorClientResponse recordReview(String id, RecordReviewRequest request) {
        AdvisorClient client = requireClient(id);
        client.recordReview(request.getReviewDate());
        log.info("Advisor client review recorded reviewDate={}", request.getReviewDate());
        return new AdvisorClientResponse(client);
    }

    public AdvisorBookSummaryResponse bookSummary(String advisorId) {
        List<AdvisorClient> clients = store.values().stream()
                .filter(client -> advisorId == null
                        || advisorId.equals(client.getAdvisorId()))
                .toList();
        Map<RiskProfile, Long> counts = new EnumMap<>(RiskProfile.class);
        for (RiskProfile profile : RiskProfile.values()) {
            counts.put(profile, 0L);
        }
        BigDecimal totalAssets = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        long needingReview = 0;
        for (AdvisorClient client : clients) {
            counts.merge(client.getRiskProfile(), 1L, Long::sum);
            totalAssets = totalAssets.add(client.getTotalAssets());
            if (client.isReviewDue()) {
                needingReview++;
            }
        }
        return new AdvisorBookSummaryResponse(clients.size(), totalAssets, counts,
                needingReview);
    }

    private AdvisorClient requireClient(String id) {
        AdvisorClient client = store.get(id);
        if (client == null) {
            throw new AdvisorClientNotFoundException(id);
        }
        return client;
    }
}
