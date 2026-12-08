package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.AssetClass;
import java.math.BigDecimal;
import java.util.Map;

public class HoldingsSummaryResponse {
    private final int holdingCount;
    private final BigDecimal totalMarketValue;
    private final Map<AssetClass, Long> countsByAssetClass;
    private final Map<AssetClass, BigDecimal> valueByAssetClass;

    public HoldingsSummaryResponse(int holdingCount, BigDecimal totalMarketValue,
            Map<AssetClass, Long> countsByAssetClass,
            Map<AssetClass, BigDecimal> valueByAssetClass) {
        this.holdingCount = holdingCount;
        this.totalMarketValue = totalMarketValue;
        this.countsByAssetClass = countsByAssetClass;
        this.valueByAssetClass = valueByAssetClass;
    }

    public int getHoldingCount() { return holdingCount; }
    public BigDecimal getTotalMarketValue() { return totalMarketValue; }
    public Map<AssetClass, Long> getCountsByAssetClass() { return countsByAssetClass; }
    public Map<AssetClass, BigDecimal> getValueByAssetClass() { return valueByAssetClass; }
}
