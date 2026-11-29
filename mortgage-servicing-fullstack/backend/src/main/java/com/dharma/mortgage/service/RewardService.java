package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.CreateRewardAccountRequest;
import com.dharma.mortgage.dto.EarnPointsRequest;
import com.dharma.mortgage.dto.RedeemPointsRequest;
import com.dharma.mortgage.dto.RewardAccountResponse;
import com.dharma.mortgage.dto.RewardSummaryResponse;
import com.dharma.mortgage.model.RewardAccount;
import com.dharma.mortgage.model.RewardTier;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Field Rewards accounts: earn points for completed field activities,
 * redeem them for rewards, and track the tier each account has reached.
 * Rules enforced here and not in the controller:
 * <ul>
 *   <li>An earn with a replayed idempotency key is a no-op — a retried
 *       request cannot double-credit the account.</li>
 *   <li>A redemption above the balance is rejected, never partially applied.</li>
 *   <li>The tier follows lifetime points earned, so redeeming never drops
 *       the tier.</li>
 *   <li>The ledger replays to the current balance: every entry records the
 *       balance after it was applied.</li>
 * </ul>
 * Logging never includes agent ids or display names.
 */
@Service
public class RewardService {
    private static final Logger log = LoggerFactory.getLogger(RewardService.class);
    private final ConcurrentMap<String, RewardAccount> store = new ConcurrentHashMap<>();

    public RewardAccountResponse createAccount(CreateRewardAccountRequest request) {
        RewardAccount account = new RewardAccount(request.getAgentId(), request.getDisplayName());
        store.put(account.getId(), account);
        log.info("Reward account created");
        return new RewardAccountResponse(account);
    }

    public RewardAccountResponse getAccount(String id) {
        return new RewardAccountResponse(requireAccount(id));
    }

    public List<RewardAccountResponse> listAccounts() {
        return store.values().stream().map(RewardAccountResponse::new).toList();
    }

    public RewardAccountResponse earnPoints(String id, EarnPointsRequest request) {
        RewardAccount account = requireAccount(id);
        boolean credited = account.earn(request.getPoints(), request.getActivity(),
                request.getIdempotencyKey());
        log.info("Reward points earn credited={} points={}", credited, request.getPoints());
        return new RewardAccountResponse(account);
    }

    public RewardAccountResponse redeemPoints(String id, RedeemPointsRequest request) {
        RewardAccount account = requireAccount(id);
        if (!account.redeem(request.getPoints(), request.getReward())) {
            throw new InsufficientPointsException(request.getPoints(), account.getPointsBalance());
        }
        log.info("Reward points redeemed points={}", request.getPoints());
        return new RewardAccountResponse(account);
    }

    public RewardSummaryResponse summary() {
        Map<RewardTier, Long> counts = new EnumMap<>(RewardTier.class);
        for (RewardTier tier : RewardTier.values()) {
            counts.put(tier, 0L);
        }
        long totalPointsOutstanding = 0;
        long totalLifetimePoints = 0;
        for (RewardAccount account : store.values()) {
            counts.merge(account.getTier(), 1L, Long::sum);
            totalPointsOutstanding += account.getPointsBalance();
            totalLifetimePoints += account.getLifetimePoints();
        }
        return new RewardSummaryResponse(store.size(), totalPointsOutstanding,
                totalLifetimePoints, counts);
    }

    private RewardAccount requireAccount(String id) {
        RewardAccount account = store.get(id);
        if (account == null) {
            throw new RewardAccountNotFoundException(id);
        }
        return account;
    }
}
