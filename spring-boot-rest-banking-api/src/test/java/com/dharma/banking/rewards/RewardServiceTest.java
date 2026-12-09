package com.dharma.banking.rewards;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.dto.BatchAccrualReport;
import com.dharma.banking.dto.BatchAccrualRequest;
import com.dharma.banking.dto.RewardAccountResponse;
import com.dharma.banking.dto.RewardActivityResponse;
import com.dharma.banking.dto.RewardPointsRequest;
import java.util.List;
import org.junit.jupiter.api.Test;

class RewardServiceTest {
    private final RewardService service = new RewardService();

    private RewardPointsRequest points(long amount, String source, String key) {
        RewardPointsRequest request = new RewardPointsRequest();
        request.setPoints(amount);
        request.setSource(source);
        request.setIdempotencyKey(key);
        return request;
    }

    private String createAccount(String reference) {
        return service.createAccount(reference).getId();
    }

    @Test
    void newAccountStartsAtZeroBronze() {
        RewardAccountResponse account = service.createAccount("ADV-1001");
        assertEquals(0L, account.getPointsBalance());
        assertEquals("BRONZE", account.getTier());
    }

    @Test
    void earnMovesTierToSilverAtOneThousand() {
        String id = createAccount("ADV-1002");
        service.earn(id, points(1000L, "NEW_BUSINESS", "earn-silver"));
        assertEquals(1000L, service.getAccount(id).getPointsBalance());
        assertEquals("SILVER", service.getAccount(id).getTier());
    }

    @Test
    void earnMovesTierToGoldAtFiveThousand() {
        String id = createAccount("ADV-1003");
        service.earn(id, points(5000L, "NEW_BUSINESS", "earn-gold"));
        assertEquals("GOLD", service.getAccount(id).getTier());
    }

    @Test
    void idempotentEarnReplayMovesPointsOnce() {
        String id = createAccount("ADV-1004");
        service.earn(id, points(250L, "CLIENT_REVIEW", "earn-dup"));
        RewardActivityResponse replayed = service.earn(id, points(250L, "CLIENT_REVIEW", "earn-dup"));
        assertEquals(250L, service.getAccount(id).getPointsBalance());
        assertEquals("APPLIED", replayed.getStatus());
    }

    @Test
    void redeemReducesBalance() {
        String id = createAccount("ADV-1005");
        service.earn(id, points(800L, "NEW_BUSINESS", "earn-redeem"));
        RewardActivityResponse redeemed = service.redeem(id, points(300L, "GIFT_CARD", "redeem-1"));
        assertEquals("APPLIED", redeemed.getStatus());
        assertEquals(500L, service.getAccount(id).getPointsBalance());
    }

    @Test
    void redeemPastBalanceIsDeclinedAndBalanceUntouched() {
        String id = createAccount("ADV-1006");
        service.earn(id, points(100L, "NEW_BUSINESS", "earn-decline"));
        RewardActivityResponse declined = service.redeem(id, points(400L, "GIFT_CARD", "redeem-decline"));
        assertEquals("DECLINED", declined.getStatus());
        assertEquals("INSUFFICIENT_POINTS", declined.getReason());
        assertEquals(100L, service.getAccount(id).getPointsBalance());
        assertEquals(2, service.listActivities(id).size());
    }

    @Test
    void nonPositivePointsAreRejected() {
        String id = createAccount("ADV-1007");
        assertThrows(IllegalArgumentException.class,
                () -> service.earn(id, points(0L, "NEW_BUSINESS", "earn-zero")));
        assertThrows(IllegalArgumentException.class,
                () -> service.redeem(id, points(-5L, "GIFT_CARD", "redeem-neg")));
    }

    @Test
    void unknownAccountThrowsNotFound() {
        assertThrows(RewardAccountNotFoundException.class,
                () -> service.earn("does-not-exist", points(10L, "NEW_BUSINESS", "earn-404")));
    }

    @Test
    void batchAccrualAppliesAllAndReconciles() {
        String first = createAccount("ADV-1008");
        String second = createAccount("ADV-1009");
        BatchAccrualRequest request = new BatchAccrualRequest();
        BatchAccrualRequest.AccrualEntry one = new BatchAccrualRequest.AccrualEntry();
        one.setAccountId(first);
        one.setPoints(300L);
        one.setSource("NEW_BUSINESS");
        one.setIdempotencyKey("batch-1");
        BatchAccrualRequest.AccrualEntry two = new BatchAccrualRequest.AccrualEntry();
        two.setAccountId(second);
        two.setPoints(700L);
        two.setSource("TRAINING");
        two.setIdempotencyKey("batch-2");
        request.setEntries(List.of(one, two));
        BatchAccrualReport report = service.runBatchAccrual(request);
        assertEquals(2, report.getEntriesReceived());
        assertEquals(2, report.getApplied());
        assertEquals(0, report.getQuarantined());
        assertEquals(1000L, report.getTotalPointsApplied());
        assertTrue(report.isClean());
        assertEquals(300L, service.getAccount(first).getPointsBalance());
        assertEquals(700L, service.getAccount(second).getPointsBalance());
    }

    @Test
    void batchAccrualQuarantinesBadEntriesAndReconciles() {
        String good = createAccount("ADV-1010");
        BatchAccrualRequest request = new BatchAccrualRequest();
        BatchAccrualRequest.AccrualEntry ok = new BatchAccrualRequest.AccrualEntry();
        ok.setAccountId(good);
        ok.setPoints(200L);
        ok.setSource("NEW_BUSINESS");
        BatchAccrualRequest.AccrualEntry unknown = new BatchAccrualRequest.AccrualEntry();
        unknown.setAccountId("no-such-account");
        unknown.setPoints(500L);
        unknown.setSource("NEW_BUSINESS");
        BatchAccrualRequest.AccrualEntry badPoints = new BatchAccrualRequest.AccrualEntry();
        badPoints.setAccountId(good);
        badPoints.setPoints(0L);
        badPoints.setSource("NEW_BUSINESS");
        request.setEntries(List.of(ok, unknown, badPoints));
        BatchAccrualReport report = service.runBatchAccrual(request);
        assertEquals(3, report.getEntriesReceived());
        assertEquals(1, report.getApplied());
        assertEquals(2, report.getQuarantined());
        assertEquals(200L, report.getTotalPointsApplied());
        assertEquals(report.getEntriesReceived(),
                report.getApplied() + report.getQuarantined());
        assertEquals("UNKNOWN_ACCOUNT", report.getQuarantinedEntries().get(0).getReason());
        assertEquals("INVALID_POINTS", report.getQuarantinedEntries().get(1).getReason());
        assertEquals(200L, service.getAccount(good).getPointsBalance());
    }

    @Test
    void eventsReplayInWriteOrder() {
        String id = createAccount("ADV-1011");
        service.earn(id, points(100L, "NEW_BUSINESS", "earn-evt"));
        service.redeem(id, points(40L, "GIFT_CARD", "redeem-evt"));
        List<RewardEvent> events = service.eventsFor(id);
        assertEquals(3, events.size());
        assertEquals("ACCOUNT_CREATED", events.get(0).getType());
        assertEquals("POINTS_EARNED", events.get(1).getType());
        assertEquals("POINTS_REDEEMED", events.get(2).getType());
        assertEquals(id, events.get(2).partitionKey());
    }
}
