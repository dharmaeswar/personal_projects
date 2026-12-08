package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.CorporateActionResponse;
import com.dharma.mortgage.dto.CreateCorporateActionRequest;
import com.dharma.mortgage.dto.CreateHoldingRequest;
import com.dharma.mortgage.dto.CreateSettlementRequest;
import com.dharma.mortgage.dto.FailSettlementRequest;
import com.dharma.mortgage.dto.HoldingResponse;
import com.dharma.mortgage.dto.HoldingsSummaryResponse;
import com.dharma.mortgage.dto.SettlementResponse;
import com.dharma.mortgage.model.AssetClass;
import com.dharma.mortgage.model.CorporateAction;
import com.dharma.mortgage.model.SecurityHolding;
import com.dharma.mortgage.model.SettlementInstruction;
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
 * Securities servicing for custody accounts: holdings by account, corporate
 * actions on held securities, and settlement instructions against holdings.
 * Rules enforced here and not in the controller:
 * <ul>
 *   <li>A settlement quantity can never exceed the holding's quantity.</li>
 *   <li>A settlement instruction is PENDING until settled or failed, and
 *       both end states are terminal.</li>
 *   <li>A corporate action moves ANNOUNCED -&gt; ELECTION_OPEN -&gt; PROCESSED,
 *       never backwards.</li>
 *   <li>Money is BigDecimal, scale 2; quantities are never negative.</li>
 * </ul>
 * Logging never includes account identifiers or security names.
 */
@Service
public class SecuritiesService {
    private static final Logger log = LoggerFactory.getLogger(SecuritiesService.class);
    private final ConcurrentMap<String, SecurityHolding> holdings =
            new ConcurrentHashMap<>();
    private final ConcurrentMap<String, CorporateAction> actions =
            new ConcurrentHashMap<>();
    private final ConcurrentMap<String, SettlementInstruction> settlements =
            new ConcurrentHashMap<>();

    public HoldingResponse createHolding(CreateHoldingRequest request) {
        SecurityHolding holding = new SecurityHolding(request.getAccountId(),
                request.getCusip(), request.getSecurityName(),
                request.getAssetClass(), request.getQuantity(),
                request.getMarketValue());
        holdings.put(holding.getId(), holding);
        log.info("Security holding created assetClass={}", request.getAssetClass());
        return new HoldingResponse(holding);
    }

    public HoldingResponse getHolding(String id) {
        return new HoldingResponse(requireHolding(id));
    }

    public List<HoldingResponse> listHoldings(String accountId) {
        return holdings.values().stream()
                .filter(holding -> accountId == null
                        || accountId.equals(holding.getAccountId()))
                .map(HoldingResponse::new)
                .toList();
    }

    public HoldingsSummaryResponse holdingsSummary(String accountId) {
        List<SecurityHolding> held = holdings.values().stream()
                .filter(holding -> accountId == null
                        || accountId.equals(holding.getAccountId()))
                .toList();
        Map<AssetClass, Long> counts = new EnumMap<>(AssetClass.class);
        Map<AssetClass, BigDecimal> values = new EnumMap<>(AssetClass.class);
        for (AssetClass assetClass : AssetClass.values()) {
            counts.put(assetClass, 0L);
            values.put(assetClass, BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP));
        }
        BigDecimal total = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        for (SecurityHolding holding : held) {
            counts.merge(holding.getAssetClass(), 1L, Long::sum);
            values.merge(holding.getAssetClass(), holding.getMarketValue(),
                    BigDecimal::add);
            total = total.add(holding.getMarketValue());
        }
        return new HoldingsSummaryResponse(held.size(), total, counts, values);
    }

    public CorporateActionResponse createCorporateAction(
            CreateCorporateActionRequest request) {
        CorporateAction action = new CorporateAction(request.getCusip(),
                request.getActionType(), request.getElectionDeadline());
        actions.put(action.getId(), action);
        log.info("Corporate action recorded actionType={}", request.getActionType());
        return new CorporateActionResponse(action);
    }

    public List<CorporateActionResponse> listCorporateActions(String cusip) {
        return actions.values().stream()
                .filter(action -> cusip == null || cusip.equals(action.getCusip()))
                .map(CorporateActionResponse::new)
                .toList();
    }

    public CorporateActionResponse openElection(String id) {
        CorporateAction action = requireAction(id);
        try {
            action.openElection();
        } catch (IllegalStateException ex) {
            throw new InvalidSettlementStateException(ex.getMessage());
        }
        return new CorporateActionResponse(action);
    }

    public CorporateActionResponse processAction(String id) {
        CorporateAction action = requireAction(id);
        try {
            action.markProcessed();
        } catch (IllegalStateException ex) {
            throw new InvalidSettlementStateException(ex.getMessage());
        }
        return new CorporateActionResponse(action);
    }

    public SettlementResponse createSettlement(CreateSettlementRequest request) {
        SecurityHolding holding = requireHolding(request.getHoldingId());
        if (request.getQuantity().compareTo(holding.getQuantity()) > 0) {
            throw new IllegalArgumentException(
                    "Settlement quantity cannot exceed the holding quantity");
        }
        SettlementInstruction instruction = new SettlementInstruction(
                request.getHoldingId(), request.getQuantity(),
                request.getSettlementDate());
        settlements.put(instruction.getId(), instruction);
        log.info("Settlement instruction created settlementDate={}",
                request.getSettlementDate());
        return new SettlementResponse(instruction);
    }

    public List<SettlementResponse> listSettlements(String holdingId) {
        return settlements.values().stream()
                .filter(instruction -> holdingId == null
                        || holdingId.equals(instruction.getHoldingId()))
                .map(SettlementResponse::new)
                .toList();
    }

    public SettlementResponse settle(String id) {
        SettlementInstruction instruction = requireSettlement(id);
        try {
            instruction.settle();
        } catch (IllegalStateException ex) {
            throw new InvalidSettlementStateException(ex.getMessage());
        }
        log.info("Settlement instruction settled");
        return new SettlementResponse(instruction);
    }

    public SettlementResponse failSettlement(String id, FailSettlementRequest request) {
        SettlementInstruction instruction = requireSettlement(id);
        try {
            instruction.fail(request.getReason());
        } catch (IllegalStateException ex) {
            throw new InvalidSettlementStateException(ex.getMessage());
        }
        log.info("Settlement instruction failed");
        return new SettlementResponse(instruction);
    }

    private SecurityHolding requireHolding(String id) {
        SecurityHolding holding = holdings.get(id);
        if (holding == null) {
            throw new HoldingNotFoundException(id);
        }
        return holding;
    }

    private CorporateAction requireAction(String id) {
        CorporateAction action = actions.get(id);
        if (action == null) {
            throw new InvalidSettlementStateException(
                    "Corporate action not found: " + id);
        }
        return action;
    }

    private SettlementInstruction requireSettlement(String id) {
        SettlementInstruction instruction = settlements.get(id);
        if (instruction == null) {
            throw new SettlementNotFoundException(id);
        }
        return instruction;
    }
}
