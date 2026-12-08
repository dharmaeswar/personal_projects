package com.dharma.mortgage;

import com.dharma.mortgage.dto.CreateCorporateActionRequest;
import com.dharma.mortgage.dto.CreateHoldingRequest;
import com.dharma.mortgage.dto.CreateSettlementRequest;
import com.dharma.mortgage.dto.FailSettlementRequest;
import com.dharma.mortgage.model.AssetClass;
import com.dharma.mortgage.model.CorporateActionType;
import com.dharma.mortgage.model.SettlementStatus;
import com.dharma.mortgage.service.HoldingNotFoundException;
import com.dharma.mortgage.service.InvalidSettlementStateException;
import com.dharma.mortgage.service.SecuritiesService;
import java.math.BigDecimal;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class SecuritiesServiceTest {
    private final SecuritiesService service = new SecuritiesService();

    private String createHolding(String accountId, String cusip, String quantity,
            String marketValue) {
        CreateHoldingRequest request = new CreateHoldingRequest();
        request.setAccountId(accountId);
        request.setCusip(cusip);
        request.setSecurityName("Demo Security");
        request.setAssetClass(AssetClass.EQUITY);
        request.setQuantity(new BigDecimal(quantity));
        request.setMarketValue(new BigDecimal(marketValue));
        return service.createHolding(request).getId();
    }

    private String createSettlement(String holdingId, String quantity,
            LocalDate date) {
        CreateSettlementRequest request = new CreateSettlementRequest();
        request.setHoldingId(holdingId);
        request.setQuantity(new BigDecimal(quantity));
        request.setSettlementDate(date);
        return service.createSettlement(request).getId();
    }

    @Test
    void newHoldingIsStoredWithItsMarketValue() {
        var holding = service.getHolding(
                createHolding("CUST-1001", "037833100", "100", "25410.50"));
        assertEquals("CUST-1001", holding.getAccountId());
        assertEquals(new BigDecimal("25410.50"), holding.getMarketValue());
        assertEquals(AssetClass.EQUITY, holding.getAssetClass());
    }

    @Test
    void shortCusipIsRejected() {
        CreateHoldingRequest request = new CreateHoldingRequest();
        request.setAccountId("CUST-1001");
        request.setCusip("03783");
        request.setSecurityName("Demo Security");
        request.setAssetClass(AssetClass.EQUITY);
        request.setQuantity(new BigDecimal("10"));
        request.setMarketValue(new BigDecimal("100.00"));
        assertThrows(IllegalArgumentException.class,
                () -> service.createHolding(request));
    }

    @Test
    void zeroQuantityHoldingIsRejected() {
        CreateHoldingRequest request = new CreateHoldingRequest();
        request.setAccountId("CUST-1001");
        request.setCusip("037833100");
        request.setSecurityName("Demo Security");
        request.setAssetClass(AssetClass.FUND);
        request.setQuantity(BigDecimal.ZERO);
        request.setMarketValue(new BigDecimal("100.00"));
        assertThrows(IllegalArgumentException.class,
                () -> service.createHolding(request));
    }

    @Test
    void holdingsSummaryTotalsMarketValueByAssetClass() {
        createHolding("CUST-2002", "037833100", "100", "1000.00");
        createHolding("CUST-2002", "594918104", "50", "2500.00");
        createHolding("CUST-9999", "037833100", "10", "9999.00");
        var summary = service.holdingsSummary("CUST-2002");
        assertEquals(2, summary.getHoldingCount());
        assertEquals(new BigDecimal("3500.00"), summary.getTotalMarketValue());
        assertEquals(2L, summary.getCountsByAssetClass().get(AssetClass.EQUITY));
    }

    @Test
    void corporateActionMovesThroughItsLifecycle() {
        CreateCorporateActionRequest request = new CreateCorporateActionRequest();
        request.setCusip("037833100");
        request.setActionType(CorporateActionType.DIVIDEND);
        request.setElectionDeadline(LocalDate.now().plusDays(10));
        var action = service.createCorporateAction(request);
        assertEquals("ANNOUNCED", action.getStatus().name());
        var opened = service.openElection(action.getId());
        assertEquals("ELECTION_OPEN", opened.getStatus().name());
        var processed = service.processAction(action.getId());
        assertEquals("PROCESSED", processed.getStatus().name());
    }

    @Test
    void processingBeforeElectionOpenIsRejected() {
        CreateCorporateActionRequest request = new CreateCorporateActionRequest();
        request.setCusip("037833100");
        request.setActionType(CorporateActionType.STOCK_SPLIT);
        request.setElectionDeadline(LocalDate.now().plusDays(5));
        var action = service.createCorporateAction(request);
        assertThrows(InvalidSettlementStateException.class,
                () -> service.processAction(action.getId()));
    }

    @Test
    void pastElectionDeadlineIsRejected() {
        CreateCorporateActionRequest request = new CreateCorporateActionRequest();
        request.setCusip("037833100");
        request.setActionType(CorporateActionType.MERGER);
        request.setElectionDeadline(LocalDate.now().minusDays(1));
        assertThrows(IllegalArgumentException.class,
                () -> service.createCorporateAction(request));
    }

    @Test
    void settlementQuantityCannotExceedTheHolding() {
        String holdingId = createHolding("CUST-3003", "037833100", "100", "5000.00");
        assertThrows(IllegalArgumentException.class, () -> createSettlement(
                holdingId, "101", LocalDate.now().plusDays(2)));
    }

    @Test
    void settlementAgainstAnUnknownHoldingIsRejected() {
        assertThrows(HoldingNotFoundException.class, () -> createSettlement(
                "no-such-holding", "10", LocalDate.now().plusDays(2)));
    }

    @Test
    void settledInstructionCannotSettleOrFailAgain() {
        String holdingId = createHolding("CUST-4004", "037833100", "100", "5000.00");
        String settlementId = createSettlement(holdingId, "40",
                LocalDate.now().plusDays(2));
        var settled = service.settle(settlementId);
        assertEquals(SettlementStatus.SETTLED, settled.getStatus());
        assertThrows(InvalidSettlementStateException.class,
                () -> service.settle(settlementId));
        FailSettlementRequest fail = new FailSettlementRequest();
        fail.setReason("Counterparty short");
        assertThrows(InvalidSettlementStateException.class,
                () -> service.failSettlement(settlementId, fail));
    }

    @Test
    void failedInstructionKeepsItsReason() {
        String holdingId = createHolding("CUST-5005", "037833100", "100", "5000.00");
        String settlementId = createSettlement(holdingId, "25",
                LocalDate.now().plusDays(1));
        FailSettlementRequest fail = new FailSettlementRequest();
        fail.setReason("Insufficient position");
        var failed = service.failSettlement(settlementId, fail);
        assertEquals(SettlementStatus.FAILED, failed.getStatus());
        assertEquals("Insufficient position", failed.getFailureReason());
        assertTrue(service.listSettlements(holdingId).stream()
                .anyMatch(s -> s.getId().equals(settlementId)));
    }
}
