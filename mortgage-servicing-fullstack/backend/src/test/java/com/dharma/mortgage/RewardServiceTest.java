package com.dharma.mortgage;

import com.dharma.mortgage.dto.CreateRewardAccountRequest;
import com.dharma.mortgage.dto.EarnPointsRequest;
import com.dharma.mortgage.dto.RedeemPointsRequest;
import com.dharma.mortgage.service.RewardService;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class RewardServiceTest {
    private final RewardService service = new RewardService();

    private String createAccount() {
        CreateRewardAccountRequest request = new CreateRewardAccountRequest();
        request.setAgentId("AGT-1001");
        request.setDisplayName("Demo Field Agent");
        return service.createAccount(request).getId();
    }

    private EarnPointsRequest earnRequest(long points, String activity, String key) {
        EarnPointsRequest request = new EarnPointsRequest();
        request.setPoints(points);
        request.setActivity(activity);
        request.setIdempotencyKey(key);
        return request;
    }

    @Test
    void newAccountStartsAtZeroInBronzeTier() {
        var account = service.getAccount(createAccount());
        assertEquals(0, account.getPointsBalance());
        assertEquals(0, account.getLifetimePoints());
        assertEquals("BRONZE", account.getTier().name());
        assertTrue(account.getLedger().isEmpty());
    }

    @Test
    void earnMovesBalanceAndLifetimePoints() {
        String id = createAccount();
        var account = service.earnPoints(id, earnRequest(250, "COMPLETED_CLIENT_VISIT", null));
        assertEquals(250, account.getPointsBalance());
        assertEquals(250, account.getLifetimePoints());
        assertEquals(1, account.getLedger().size());
        assertEquals(250, account.getLedger().get(0).getBalanceAfter());
    }

    @Test
    void replayedIdempotencyKeyDoesNotDoubleCredit() {
        String id = createAccount();
        service.earnPoints(id, earnRequest(250, "COMPLETED_CLIENT_VISIT", "key-1"));
        var account = service.earnPoints(id, earnRequest(250, "COMPLETED_CLIENT_VISIT", "key-1"));
        assertEquals(250, account.getPointsBalance());
        assertEquals(250, account.getLifetimePoints());
        assertEquals(1, account.getLedger().size());
    }

    @Test
    void tierFollowsLifetimePoints() {
        String id = createAccount();
        service.earnPoints(id, earnRequest(999, "COMPLETED_CLIENT_VISIT", null));
        assertEquals("BRONZE", service.getAccount(id).getTier().name());
        service.earnPoints(id, earnRequest(1, "COMPLETED_CLIENT_VISIT", null));
        assertEquals("SILVER", service.getAccount(id).getTier().name());
        service.earnPoints(id, earnRequest(4000, "COMPLETED_CLIENT_VISIT", null));
        assertEquals("GOLD", service.getAccount(id).getTier().name());
    }

    @Test
    void redeemLowersBalanceButNotTier() {
        String id = createAccount();
        service.earnPoints(id, earnRequest(1200, "COMPLETED_CLIENT_VISIT", null));
        RedeemPointsRequest redeem = new RedeemPointsRequest();
        redeem.setPoints(1200);
        redeem.setReward("GIFT_CARD_25");
        var account = service.redeemPoints(id, redeem);
        assertEquals(0, account.getPointsBalance());
        assertEquals(1200, account.getLifetimePoints());
        assertEquals("SILVER", account.getTier().name());
        assertEquals(2, account.getLedger().size());
    }

    @Test
    void redeemAboveBalanceIsRejected() {
        String id = createAccount();
        service.earnPoints(id, earnRequest(100, "COMPLETED_CLIENT_VISIT", null));
        RedeemPointsRequest redeem = new RedeemPointsRequest();
        redeem.setPoints(101);
        redeem.setReward("GIFT_CARD_25");
        assertThrows(RuntimeException.class, () -> service.redeemPoints(id, redeem));
        assertEquals(100, service.getAccount(id).getPointsBalance());
        assertEquals(1, service.getAccount(id).getLedger().size());
    }

    @Test
    void summaryCountsTiersAndTotals() {
        String first = createAccount();
        String second = createAccount();
        service.earnPoints(first, earnRequest(6000, "COMPLETED_CLIENT_VISIT", null));
        service.earnPoints(second, earnRequest(500, "COMPLETED_CLIENT_VISIT", null));
        var summary = service.summary();
        assertEquals(2, summary.getTotalAccounts());
        assertEquals(6500, summary.getTotalPointsOutstanding());
        assertEquals(6500, summary.getTotalLifetimePoints());
        assertEquals(1, summary.getCountsByTier().get(
                com.dharma.mortgage.model.RewardTier.GOLD));
        assertEquals(1, summary.getCountsByTier().get(
                com.dharma.mortgage.model.RewardTier.BRONZE));
    }

    @Test
    void unknownAccountThrows() {
        assertThrows(RuntimeException.class, () -> service.getAccount("no-such-id"));
        createAccount();
        assertFalse(service.listAccounts().isEmpty());
    }
}
