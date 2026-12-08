package com.dharma.banking.digitalassets;

import com.dharma.banking.digitalassets.DigitalAssetTransfer.AssetType;
import jakarta.validation.Valid;
import java.math.BigDecimal;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/digital-assets")
public class DigitalAssetController {
    private final DigitalAssetService service;

    public DigitalAssetController(DigitalAssetService service) {
        this.service = service;
    }

    @PostMapping("/mint")
    public DigitalAssetResponse mint(@Valid @RequestBody MintRequest request) {
        return service.mint(request);
    }

    @PostMapping("/transfer")
    public DigitalAssetResponse transfer(@Valid @RequestBody DigitalAssetTransferRequest request) {
        return service.transfer(request);
    }

    @PostMapping("/burn")
    public DigitalAssetResponse burn(@Valid @RequestBody BurnRequest request) {
        return service.burn(request);
    }

    @GetMapping("/{id}")
    public DigitalAssetResponse get(@PathVariable String id) {
        return service.getTransfer(id);
    }

    @GetMapping("/wallets/{walletId}/balance")
    public BigDecimal walletBalance(@PathVariable String walletId,
            @RequestParam AssetType assetType) {
        return service.walletBalance(walletId, assetType);
    }

    @GetMapping("/events")
    public List<DigitalAssetEvent> events(
            @RequestParam(required = false) String correlationId) {
        return correlationId == null ? service.listEvents()
                : service.eventsForCorrelation(correlationId);
    }

    @PostMapping("/reconcile")
    public ReconciliationReport reconcile(@RequestBody List<ProviderStatementEntry> statement) {
        return service.reconcile(statement);
    }
}
