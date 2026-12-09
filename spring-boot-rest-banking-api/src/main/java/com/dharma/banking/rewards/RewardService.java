package com.dharma.banking.rewards;

import com.dharma.banking.dto.BatchAccrualReport;
import com.dharma.banking.dto.BatchAccrualRequest;
import com.dharma.banking.dto.RewardAccountResponse;
import com.dharma.banking.dto.RewardActivityResponse;
import com.dharma.banking.dto.RewardPointsRequest;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Field-rewards points operations. Rules enforced here, not in the controller:
 * <ul>
 *   <li>Earn and redeem amounts must be positive; anything else is rejected.</li>
 *   <li>A repeated idempotency key replays the original activity instead of
 *       moving points twice — a retried earn or redeem never double-counts.</li>
 *   <li>A redeem past the balance is recorded as DECLINED with reason
 *       INSUFFICIENT_POINTS, a business outcome, not an error; the balance
 *       is left untouched and the decline stays visible in the history.</li>
 *   <li>Every activity writes an append-only event in the same step, so a
 *       downstream consumer can never miss it.</li>
 *   <li>Batch accrual never fails the whole batch on a bad entry: an entry
 *       for an unknown account or with non-positive points is quarantined
 *       with the reason named, and the report reconciles — applied +
 *       quarantined must equal the entries received, and the applied points
 *       total must equal the points actually added to accounts.</li>
 * </ul>
 * Logs never include advisor references or account ids.
 */
@Service
public class RewardService {
    private static final Logger log = LoggerFactory.getLogger(RewardService.class);
    private final Map<String, RewardAccount> accounts = new ConcurrentHashMap<>();
    private final Map<String, List<RewardActivity>> activities = new ConcurrentHashMap<>();
    private final Map<String, RewardActivityResponse> idempotentResults = new ConcurrentHashMap<>();
    private final Map<String, List<RewardEvent>> eventLog = new ConcurrentHashMap<>();

    public RewardAccountResponse createAccount(String advisorReference) {
        RewardAccount account = new RewardAccount(advisorReference);
        accounts.put(account.getId(), account);
        recordEvent(account, null, "ACCOUNT_CREATED", "Rewards account created");
        log.info("Rewards account created");
        return new RewardAccountResponse(account);
    }

    public RewardAccountResponse getAccount(String id) {
        return new RewardAccountResponse(requireAccount(id));
    }

    public RewardActivityResponse earn(String accountId, RewardPointsRequest request) {
        return applyPoints(accountId, request, RewardActivity.Type.EARN);
    }

    public RewardActivityResponse redeem(String accountId, RewardPointsRequest request) {
        return applyPoints(accountId, request, RewardActivity.Type.REDEEM);
    }

    public List<RewardActivityResponse> listActivities(String accountId) {
        requireAccount(accountId);
        return activities.getOrDefault(accountId, List.of()).stream()
                .map(RewardActivityResponse::new)
                .toList();
    }

    public List<RewardEvent> eventsFor(String accountId) {
        requireAccount(accountId);
        return List.copyOf(eventLog.getOrDefault(accountId, List.of()));
    }

    /**
     * Batch accrual: applies a list of earn entries in one call. A bad entry
     * never fails the batch; it is quarantined with the reason named.
     */
    public BatchAccrualReport runBatchAccrual(BatchAccrualRequest request) {
        List<BatchAccrualRequest.AccrualEntry> entries = request.getEntries() == null
                ? List.of() : request.getEntries();
        int applied = 0;
        long totalPointsApplied = 0L;
        List<BatchAccrualReport.QuarantinedEntry> quarantined = new ArrayList<>();
        for (BatchAccrualRequest.AccrualEntry entry : entries) {
            RewardAccount account = accounts.get(entry.getAccountId());
            if (account == null) {
                quarantined.add(new BatchAccrualReport.QuarantinedEntry(
                        entry.getAccountId(), entry.getPoints(), "UNKNOWN_ACCOUNT"));
                continue;
            }
            if (entry.getPoints() <= 0) {
                quarantined.add(new BatchAccrualReport.QuarantinedEntry(
                        entry.getAccountId(), entry.getPoints(), "INVALID_POINTS"));
                continue;
            }
            String key = entry.getIdempotencyKey();
            if (key != null && !key.isBlank() && idempotentResults.containsKey(key)) {
                // Replay, not a second accrual: points move once.
                applied++;
                continue;
            }
            RewardActivity activity = new RewardActivity(account.getId(),
                    RewardActivity.Type.EARN, entry.getPoints(), entry.getSource(),
                    RewardActivity.Status.APPLIED, null, key);
            synchronized (account) {
                account.earn(entry.getPoints());
            }
            recordActivity(account, activity);
            recordEvent(account, activity, "POINTS_EARNED",
                    "Batch accrual applied " + entry.getPoints() + " points");
            if (key != null && !key.isBlank()) {
                idempotentResults.put(key, new RewardActivityResponse(activity));
            }
            applied++;
            totalPointsApplied += entry.getPoints();
        }
        log.info("Batch accrual finished applied={} quarantined={}", applied, quarantined.size());
        return new BatchAccrualReport(entries.size(), applied, quarantined,
                totalPointsApplied);
    }

    private RewardActivityResponse applyPoints(String accountId, RewardPointsRequest request,
                                               RewardActivity.Type type) {
        if (request.getPoints() <= 0) {
            throw new IllegalArgumentException("points must be at least 1");
        }
        String key = request.getIdempotencyKey();
        if (key != null && !key.isBlank() && idempotentResults.containsKey(key)) {
            return idempotentResults.get(key);
        }
        RewardAccount account = requireAccount(accountId);
        RewardActivity activity;
        synchronized (account) {
            if (type == RewardActivity.Type.REDEEM
                    && account.getPointsBalance() < request.getPoints()) {
                activity = new RewardActivity(account.getId(), type, request.getPoints(),
                        request.getSource(), RewardActivity.Status.DECLINED,
                        "INSUFFICIENT_POINTS", key);
                log.info("Points redeem declined: insufficient points balance");
            } else if (type == RewardActivity.Type.EARN) {
                account.earn(request.getPoints());
                activity = new RewardActivity(account.getId(), type, request.getPoints(),
                        request.getSource(), RewardActivity.Status.APPLIED, null, key);
                log.info("Points earned");
            } else {
                account.redeem(request.getPoints());
                activity = new RewardActivity(account.getId(), type, request.getPoints(),
                        request.getSource(), RewardActivity.Status.APPLIED, null, key);
                log.info("Points redeemed");
            }
        }
        recordActivity(account, activity);
        recordEvent(account, activity,
                type == RewardActivity.Type.EARN ? "POINTS_EARNED"
                        : activity.getStatus() == RewardActivity.Status.DECLINED
                                ? "POINTS_REDEEM_DECLINED" : "POINTS_REDEEMED",
                type.name() + " " + request.getPoints() + " points " + activity.getStatus().name());
        RewardActivityResponse response = new RewardActivityResponse(activity);
        if (key != null && !key.isBlank()) {
            idempotentResults.put(key, response);
        }
        return response;
    }

    private void recordActivity(RewardAccount account, RewardActivity activity) {
        activities.computeIfAbsent(account.getId(), k -> new ArrayList<>()).add(activity);
    }

    private void recordEvent(RewardAccount account, RewardActivity activity,
                             String type, String summary) {
        eventLog.computeIfAbsent(account.getId(), k -> new ArrayList<>())
                .add(new RewardEvent(type, account.getId(),
                        activity == null ? null : activity.getId(), summary));
    }

    private RewardAccount requireAccount(String id) {
        RewardAccount account = accounts.get(id);
        if (account == null) {
            throw new RewardAccountNotFoundException(id);
        }
        return account;
    }
}
