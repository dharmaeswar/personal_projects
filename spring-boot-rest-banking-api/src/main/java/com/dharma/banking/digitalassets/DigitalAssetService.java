package com.dharma.banking.digitalassets;

import com.dharma.banking.digitalassets.DigitalAssetTransfer.AssetType;
import com.dharma.banking.digitalassets.DigitalAssetTransfer.Status;
import com.dharma.banking.model.Account;
import com.dharma.banking.repository.AccountRepository;
import com.dharma.banking.service.AccountNotFoundException;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Digital-asset lifecycle for the Digital Assets side of this service:
 * mint (tokenized deposit / stablecoin backed by a bank account) -> transfer
 * between wallets -> burn (back into the account). Rules:
 * <ul>
 *   <li>Mint holds the backing amount on the source account, so a tokenized
 *       deposit can never exceed the money behind it; burn releases the hold.</li>
 *   <li>A repeated idempotency key replays the original movement instead of
 *       minting, transferring or burning twice.</li>
 *   <li>A movement that exceeds the wallet balance (transfer/burn) or the
 *       backing account's available balance (mint) is recorded as FAILED with
 *       a reason — a failure is a business outcome, not an error.</li>
 *   <li>Every state change writes an append-only outbox event in the same
 *       step, keyed by the movement's correlation id, so the whole lifecycle
 *       replays end to end across the bank application, the custody provider
 *       and the wallet layers. The outbox is in-process; it models the publish
 *       contract a messaging producer would drain, without claiming a broker.</li>
 *   <li>Reconciliation compares the local ledger against a provider statement
 *       on correlation id + amount and separates the four break types.</li>
 *   <li>The custody provider is a stand-in name, not a live integration:
 *       no real custody, wallet or blockchain connection exists here.</li>
 *   <li>Logs never include amounts, wallet ids, account ids or correlation ids.</li>
 * </ul>
 */
@Service
public class DigitalAssetService {
    private static final Logger log = LoggerFactory.getLogger(DigitalAssetService.class);
    /** Stand-in third-party SaaS custody provider; not a real vendor integration. */
    static final String PROVIDER = "CUSTODY-PROVIDER-A";

    private final AccountRepository repository;
    /** transfer id -> movement, kept in memory for this demo. */
    private final Map<String, DigitalAssetTransfer> transfers = new ConcurrentHashMap<>();
    /** idempotencyKey -> original movement, kept in memory for this demo. */
    private final Map<String, DigitalAssetTransfer> byIdempotencyKey = new ConcurrentHashMap<>();
    /** walletId + "|" + assetType -> balance, kept in memory for this demo. */
    private final Map<String, BigDecimal> walletBalances = new ConcurrentHashMap<>();
    /** Append-only outbox, in write order. */
    private final List<DigitalAssetEvent> outbox = new ArrayList<>();

    public DigitalAssetService(AccountRepository repository) {
        this.repository = repository;
    }

    public DigitalAssetResponse mint(MintRequest request) {
        if (request.getIdempotencyKey() != null
                && byIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate mint replayed from idempotency key");
            return new DigitalAssetResponse(byIdempotencyKey.get(request.getIdempotencyKey()));
        }
        String correlationId = correlationIdOrNew(request.getCorrelationId());
        Account account = requireAccount(request.getAccountId());
        DigitalAssetTransfer transfer;
        synchronized (account) {
            if (account.getAvailableBalance().compareTo(request.getAmount()) < 0) {
                transfer = new DigitalAssetTransfer(request.getWalletId(), request.getAccountId(),
                        request.getAssetType(), PROVIDER, request.getAmount(),
                        request.getCurrency(), request.getIdempotencyKey(), correlationId,
                        Status.FAILED, "INSUFFICIENT_ACCOUNT_FUNDS");
                log.info("Mint failed: insufficient available funds in backing account");
            } else {
                account.placeHold(request.getAmount());
                creditWallet(request.getWalletId(), request.getAssetType(), request.getAmount());
                transfer = new DigitalAssetTransfer(request.getWalletId(), request.getAccountId(),
                        request.getAssetType(), PROVIDER, request.getAmount(),
                        request.getCurrency(), request.getIdempotencyKey(), correlationId,
                        Status.MINTED, null);
                log.info("Tokenized deposit minted and wallet credited");
            }
        }
        record(transfer);
        appendEvent(transfer, transfer.getStatus() == Status.MINTED
                ? "DIGITAL_ASSET_MINTED" : "DIGITAL_ASSET_MINT_FAILED");
        return new DigitalAssetResponse(transfer);
    }

    public DigitalAssetResponse transfer(DigitalAssetTransferRequest request) {
        if (request.getIdempotencyKey() != null
                && byIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate transfer replayed from idempotency key");
            return new DigitalAssetResponse(byIdempotencyKey.get(request.getIdempotencyKey()));
        }
        if (request.getFromWalletId().equals(request.getToWalletId())) {
            throw new IllegalArgumentException("A wallet cannot transfer to itself");
        }
        String correlationId = correlationIdOrNew(request.getCorrelationId());
        String key = walletKey(request.getFromWalletId(), request.getAssetType());
        DigitalAssetTransfer transfer;
        synchronized (walletBalances) {
            BigDecimal fromBalance = walletBalances.getOrDefault(key, BigDecimal.ZERO);
            if (fromBalance.compareTo(request.getAmount()) < 0) {
                transfer = new DigitalAssetTransfer(request.getFromWalletId(), null,
                        request.getAssetType(), PROVIDER, request.getAmount(),
                        request.getCurrency(), request.getIdempotencyKey(), correlationId,
                        Status.FAILED, "INSUFFICIENT_WALLET_BALANCE");
                log.info("Transfer failed: insufficient wallet balance");
            } else {
                walletBalances.put(key, fromBalance.subtract(request.getAmount()));
                creditWallet(request.getToWalletId(), request.getAssetType(), request.getAmount());
                transfer = new DigitalAssetTransfer(request.getToWalletId(), null,
                        request.getAssetType(), PROVIDER, request.getAmount(),
                        request.getCurrency(), request.getIdempotencyKey(), correlationId,
                        Status.TRANSFERRED, null);
                log.info("Digital asset transferred between wallets");
            }
        }
        record(transfer);
        appendEvent(transfer, transfer.getStatus() == Status.TRANSFERRED
                ? "DIGITAL_ASSET_TRANSFERRED" : "DIGITAL_ASSET_TRANSFER_FAILED");
        return new DigitalAssetResponse(transfer);
    }

    public DigitalAssetResponse burn(BurnRequest request) {
        if (request.getIdempotencyKey() != null
                && byIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate burn replayed from idempotency key");
            return new DigitalAssetResponse(byIdempotencyKey.get(request.getIdempotencyKey()));
        }
        String correlationId = correlationIdOrNew(request.getCorrelationId());
        // The burn settles against the earliest still-minted movement for this
        // wallet, which is the backing account the hold was placed on.
        DigitalAssetTransfer backing = earliestMintedForWallet(request.getWalletId());
        DigitalAssetTransfer transfer;
        synchronized (walletBalances) {
            BigDecimal balance = backing == null ? BigDecimal.ZERO
                    : walletBalance(request.getWalletId(), backing.getAssetType());
            if (backing == null || balance.compareTo(request.getAmount()) < 0) {
                transfer = new DigitalAssetTransfer(request.getWalletId(),
                        backing == null ? null : backing.getAccountId(),
                        backing == null ? AssetType.TOKENIZED_DEPOSIT : backing.getAssetType(),
                        PROVIDER, request.getAmount(), "USD", request.getIdempotencyKey(),
                        correlationId, Status.FAILED, "INSUFFICIENT_WALLET_BALANCE");
                log.info("Burn failed: insufficient wallet balance");
            } else {
                debitWallet(request.getWalletId(), backing.getAssetType(), request.getAmount());
                Account account = requireAccount(backing.getAccountId());
                synchronized (account) {
                    account.releaseHold(request.getAmount());
                }
                transfer = new DigitalAssetTransfer(request.getWalletId(), backing.getAccountId(),
                        backing.getAssetType(), PROVIDER, request.getAmount(), "USD",
                        request.getIdempotencyKey(), correlationId, Status.BURNED, null);
                log.info("Digital asset burned and backing hold released");
            }
        }
        record(transfer);
        appendEvent(transfer, transfer.getStatus() == Status.BURNED
                ? "DIGITAL_ASSET_BURNED" : "DIGITAL_ASSET_BURN_FAILED");
        return new DigitalAssetResponse(transfer);
    }

    public DigitalAssetResponse getTransfer(String transferId) {
        return new DigitalAssetResponse(requireTransfer(transferId));
    }

    /** Wallet balance for one asset type; zero when the wallet never held it. */
    public BigDecimal walletBalance(String walletId, AssetType assetType) {
        return walletBalances.getOrDefault(walletKey(walletId, assetType), BigDecimal.ZERO);
    }

    /** Outbox events in write order; the list returned is a copy. */
    public synchronized List<DigitalAssetEvent> listEvents() {
        return List.copyOf(outbox);
    }

    /**
     * Lifecycle replay for one movement: every event sharing its correlation
     * id, in write order. An unknown correlation id replays as an empty list,
     * never an error, so a lookup for a movement that never existed is
     * distinguishable from a movement with no events.
     */
    public synchronized List<DigitalAssetEvent> eventsForCorrelation(String correlationId) {
        List<DigitalAssetEvent> result = new ArrayList<>();
        for (DigitalAssetEvent event : outbox) {
            if (correlationId != null && correlationId.equals(event.getCorrelationId())) {
                result.add(event);
            }
        }
        return result;
    }

    /**
     * Reconciles the local ledger (MINTED/TRANSFERRED/BURNED movements only;
     * FAILED rows never left this service) against a provider statement on
     * correlation id + amount. Duplicate correlation ids in the statement are
     * reported as breaks rather than matched twice.
     */
    public ReconciliationReport reconcile(List<ProviderStatementEntry> statement) {
        Map<String, ProviderStatementEntry> byCorrelation = new HashMap<>();
        List<String> duplicates = new ArrayList<>();
        for (ProviderStatementEntry entry : statement) {
            if (byCorrelation.containsKey(entry.getCorrelationId())) {
                duplicates.add(entry.getCorrelationId());
            } else {
                byCorrelation.put(entry.getCorrelationId(), entry);
            }
        }
        int matched = 0;
        List<String> missingInProvider = new ArrayList<>();
        List<String> missingLocally = new ArrayList<>();
        List<String> amountMismatches = new ArrayList<>();
        for (DigitalAssetTransfer transfer : transfers.values()) {
            if (transfer.getStatus() == Status.FAILED) {
                continue;
            }
            ProviderStatementEntry entry = byCorrelation.get(transfer.getCorrelationId());
            if (entry == null) {
                missingInProvider.add(transfer.getCorrelationId());
            } else if (transfer.getAmount().compareTo(entry.getAmount()) != 0) {
                amountMismatches.add(transfer.getCorrelationId());
            } else {
                matched++;
            }
        }
        for (ProviderStatementEntry entry : statement) {
            boolean local = transfers.values().stream()
                    .anyMatch(t -> t.getStatus() != Status.FAILED
                            && entry.getCorrelationId().equals(t.getCorrelationId()));
            if (!local) {
                missingLocally.add(entry.getCorrelationId());
            }
        }
        return new ReconciliationReport(matched, missingInProvider, missingLocally,
                amountMismatches, duplicates);
    }

    private void record(DigitalAssetTransfer transfer) {
        transfers.put(transfer.getId(), transfer);
        if (transfer.getIdempotencyKey() != null) {
            byIdempotencyKey.put(transfer.getIdempotencyKey(), transfer);
        }
    }

    private synchronized void appendEvent(DigitalAssetTransfer transfer, String type) {
        outbox.add(new DigitalAssetEvent(type, transfer.getId(),
                transfer.getCorrelationId(), type + " " + transfer.getStatus()));
    }

    private DigitalAssetTransfer earliestMintedForWallet(String walletId) {
        DigitalAssetTransfer earliest = null;
        for (DigitalAssetTransfer transfer : transfers.values()) {
            if (walletId.equals(transfer.getWalletId())
                    && transfer.getStatus() == Status.MINTED
                    && (earliest == null
                            || transfer.getCreatedAt().isBefore(earliest.getCreatedAt()))) {
                earliest = transfer;
            }
        }
        return earliest;
    }

    private void creditWallet(String walletId, AssetType assetType, BigDecimal amount) {
        String key = walletKey(walletId, assetType);
        walletBalances.merge(key, amount, BigDecimal::add);
    }

    private void debitWallet(String walletId, AssetType assetType, BigDecimal amount) {
        String key = walletKey(walletId, assetType);
        walletBalances.merge(key, amount.negate(), BigDecimal::add);
    }

    private String walletKey(String walletId, AssetType assetType) {
        return walletId + "|" + (assetType == null ? "*" : assetType.name());
    }

    private String correlationIdOrNew(String correlationId) {
        return correlationId != null && !correlationId.isBlank()
                ? correlationId : UUID.randomUUID().toString();
    }

    private DigitalAssetTransfer requireTransfer(String transferId) {
        DigitalAssetTransfer transfer = transfers.get(transferId);
        if (transfer == null) {
            throw new IllegalArgumentException("Digital asset transfer not found: " + transferId);
        }
        return transfer;
    }

    private Account requireAccount(String id) {
        return repository.findById(id).orElseThrow(() -> new AccountNotFoundException(id));
    }
}
