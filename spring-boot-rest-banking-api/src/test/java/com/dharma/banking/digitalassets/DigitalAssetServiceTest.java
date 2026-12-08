package com.dharma.banking.digitalassets;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.digitalassets.DigitalAssetTransfer.AssetType;
import com.dharma.banking.digitalassets.DigitalAssetTransfer.Status;
import com.dharma.banking.dto.CreateAccountRequest;
import com.dharma.banking.repository.InMemoryAccountRepository;
import com.dharma.banking.service.AccountService;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class DigitalAssetServiceTest {
    private DigitalAssetService service;
    private InMemoryAccountRepository repository;

    @BeforeEach
    void setUp() {
        repository = new InMemoryAccountRepository();
        service = new DigitalAssetService(repository);
    }

    private String createAccount(String balance) {
        CreateAccountRequest request = new CreateAccountRequest();
        request.setOwnerName("Ada Lovelace");
        request.setAccountType("CHECKING");
        request.setOpeningBalance(new BigDecimal(balance));
        return new AccountService(repository).createAccount(request).getId();
    }

    private MintRequest mint(String accountId, String walletId, String amount, String key) {
        MintRequest request = new MintRequest();
        request.setAccountId(accountId);
        request.setWalletId(walletId);
        request.setAssetType(AssetType.TOKENIZED_DEPOSIT);
        request.setAmount(new BigDecimal(amount));
        request.setCurrency("USD");
        request.setIdempotencyKey(key);
        request.setCorrelationId("corr-" + key);
        return request;
    }

    @Test
    void mintHoldsBackingFundsAndCreditsWallet() {
        String accountId = createAccount("500.00");
        DigitalAssetResponse response = service.mint(mint(accountId, "wallet-1", "200.00", "k1"));
        assertEquals(Status.MINTED, response.getStatus());
        assertEquals(new BigDecimal("200.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
        assertEquals(new BigDecimal("300.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void mintBeyondAvailableBalanceFailsWithoutTouchingWallet() {
        String accountId = createAccount("100.00");
        DigitalAssetResponse response = service.mint(mint(accountId, "wallet-1", "150.00", "k2"));
        assertEquals(Status.FAILED, response.getStatus());
        assertEquals("INSUFFICIENT_ACCOUNT_FUNDS", response.getReason());
        assertEquals(BigDecimal.ZERO,
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
    }

    @Test
    void replayedMintIdempotencyKeyReturnsOriginalWithoutDoubleMint() {
        String accountId = createAccount("500.00");
        DigitalAssetResponse first = service.mint(mint(accountId, "wallet-1", "100.00", "k3"));
        DigitalAssetResponse replay = service.mint(mint(accountId, "wallet-1", "100.00", "k3"));
        assertEquals(first.getId(), replay.getId());
        assertEquals(new BigDecimal("100.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
        assertEquals(new BigDecimal("400.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void transferMovesBalanceBetweenWallets() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "200.00", "k4"));
        DigitalAssetTransferRequest request = new DigitalAssetTransferRequest();
        request.setFromWalletId("wallet-1");
        request.setToWalletId("wallet-2");
        request.setAssetType(AssetType.TOKENIZED_DEPOSIT);
        request.setAmount(new BigDecimal("75.00"));
        request.setCurrency("USD");
        request.setIdempotencyKey("k5");
        request.setCorrelationId("corr-k5");
        DigitalAssetResponse response = service.transfer(request);
        assertEquals(Status.TRANSFERRED, response.getStatus());
        assertEquals(new BigDecimal("125.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
        assertEquals(new BigDecimal("75.00"),
                service.walletBalance("wallet-2", AssetType.TOKENIZED_DEPOSIT));
    }

    @Test
    void transferBeyondWalletBalanceFails() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "50.00", "k6"));
        DigitalAssetTransferRequest request = new DigitalAssetTransferRequest();
        request.setFromWalletId("wallet-1");
        request.setToWalletId("wallet-2");
        request.setAssetType(AssetType.TOKENIZED_DEPOSIT);
        request.setAmount(new BigDecimal("60.00"));
        request.setCurrency("USD");
        request.setIdempotencyKey("k7");
        DigitalAssetResponse response = service.transfer(request);
        assertEquals(Status.FAILED, response.getStatus());
        assertEquals("INSUFFICIENT_WALLET_BALANCE", response.getReason());
        assertEquals(new BigDecimal("50.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
    }

    @Test
    void transferToSameWalletIsRejected() {
        DigitalAssetTransferRequest request = new DigitalAssetTransferRequest();
        request.setFromWalletId("wallet-1");
        request.setToWalletId("wallet-1");
        request.setAssetType(AssetType.TOKENIZED_DEPOSIT);
        request.setAmount(new BigDecimal("10.00"));
        request.setCurrency("USD");
        assertThrows(IllegalArgumentException.class, () -> service.transfer(request));
    }

    @Test
    void burnReleasesBackingHoldAndDebitsWallet() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "200.00", "k8"));
        BurnRequest request = new BurnRequest();
        request.setWalletId("wallet-1");
        request.setAmount(new BigDecimal("80.00"));
        request.setIdempotencyKey("k9");
        request.setCorrelationId("corr-k9");
        DigitalAssetResponse response = service.burn(request);
        assertEquals(Status.BURNED, response.getStatus());
        assertEquals(new BigDecimal("120.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
        assertEquals(new BigDecimal("380.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void burnBeyondWalletBalanceFails() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "40.00", "k10"));
        BurnRequest request = new BurnRequest();
        request.setWalletId("wallet-1");
        request.setAmount(new BigDecimal("50.00"));
        request.setIdempotencyKey("k11");
        DigitalAssetResponse response = service.burn(request);
        assertEquals(Status.FAILED, response.getStatus());
        assertEquals(new BigDecimal("40.00"),
                service.walletBalance("wallet-1", AssetType.TOKENIZED_DEPOSIT));
    }

    @Test
    void eventsReplayByCorrelationIdInWriteOrder() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "100.00", "k12"));
        List<DigitalAssetEvent> events = service.eventsForCorrelation("corr-k12");
        assertEquals(1, events.size());
        assertEquals("DIGITAL_ASSET_MINTED", events.get(0).getType());
        assertTrue(service.eventsForCorrelation("corr-never-existed").isEmpty());
    }

    @Test
    void reconcileMatchesCleanStatement() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "100.00", "k13"));
        ProviderStatementEntry entry = new ProviderStatementEntry();
        entry.setCorrelationId("corr-k13");
        entry.setAmount(new BigDecimal("100.00"));
        entry.setStatus("SETTLED");
        ReconciliationReport report = service.reconcile(List.of(entry));
        assertTrue(report.isClean());
        assertEquals(1, report.getMatched());
    }

    @Test
    void reconcileSeparatesAllFourBreakTypes() {
        String accountId = createAccount("500.00");
        service.mint(mint(accountId, "wallet-1", "100.00", "k14"));
        service.mint(mint(accountId, "wallet-1", "50.00", "k15"));
        ProviderStatementEntry wrongAmount = new ProviderStatementEntry();
        wrongAmount.setCorrelationId("corr-k14");
        wrongAmount.setAmount(new BigDecimal("99.00"));
        wrongAmount.setStatus("SETTLED");
        ProviderStatementEntry missingLocally = new ProviderStatementEntry();
        missingLocally.setCorrelationId("corr-ghost");
        missingLocally.setAmount(new BigDecimal("10.00"));
        missingLocally.setStatus("SETTLED");
        ProviderStatementEntry duplicate = new ProviderStatementEntry();
        duplicate.setCorrelationId("corr-k14");
        duplicate.setAmount(new BigDecimal("99.00"));
        duplicate.setStatus("SETTLED");
        ReconciliationReport report = service.reconcile(
                List.of(wrongAmount, missingLocally, duplicate));
        assertEquals(List.of("corr-k15"), report.getMissingInProvider());
        assertEquals(List.of("corr-ghost"), report.getMissingLocally());
        assertEquals(List.of("corr-k14"), report.getAmountMismatches());
        assertEquals(List.of("corr-k14"), report.getDuplicateCorrelationIds());
    }
}
