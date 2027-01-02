# Spring Boot REST Banking API

A Spring Boot 3 REST service for retail banking account operations, built as a role
project for a Java / Spring Boot Software Engineer role (Bank of America, Software
Engineer I – Java). It covers the JD's core stack: Java 17, Spring Boot, REST services,
JUnit 5, JSON, Git, and CI/CD (GitHub Actions), plus the secure-coding and AI-assisted
engineering practices the posting asks for. The card-payment authorization and
transaction-switch routing below were added for the Mastercard Software Engineer II
role (R-290657, O'Fallon, MO, Dec 4, 2026): authorize / capture / void with holds,
BIN-based network routing, and switch decision metrics.

The API-routing and observability layer below was added for the Oracle OCI SPLAT
Core Infrastructure Engineer 2 role (Job 342848): request-path services, traffic
management, and operational controls for high-throughput Java services.

The Spring Actuator endpoints and the paginated transaction-history endpoint were
added for the Aflac Software Engineer III role (Job 8854, Nov 28, 2026): the JD
names Spring Actuator and paginated collections with `isEmpty()` vs. `size() > 0`
as explicit practices, so both are implemented here with tests.

The dispensing-order module (`pharmacy/`, `POST /api/dispensing-orders`) was
added for the Cardinal Health Engineer, Application Development and Maintenance
role (Req 20192095, Dec 9, 2026): it models extracting one legacy
pharmacy-platform function into a cloud-native Spring Boot microservice — a
dispensing order moves RECEIVED -> PREPARED -> QA_RELEASED -> DISPATCHED, can
be CANCELLED from RECEIVED or PREPARED only, replays an idempotency key instead
of creating a duplicate order, and writes an append-only event per transition
in the same step. Orders carry only a de-identified reference, never a patient
name, and all data is synthetic demo data; nothing here describes a real
Cardinal Health or Nuclear Pharmacy system.

All data is synthetic demo data. There is no Bank of America affiliation, no real
account data, and no production system behind this service.

## What it does

- Create, list, and fetch accounts (`CHECKING` / `SAVINGS`) with an opening balance.
- Deposit and withdraw with validation; withdrawals that exceed the balance are
  rejected with HTTP 422 and leave the balance untouched.
- Transfer between accounts with an idempotency key: replaying the same key returns
  the original result instead of moving money twice.
- Transaction history per account.

## Money rules (secure coding)

- Money is always `BigDecimal` at scale 2 — `double` is never used for money.
- Transfers lock both accounts in id order, so opposite-direction concurrent
  transfers cannot deadlock; a self-transfer is rejected.
- Request validation runs on every write (`jakarta.validation`); bad input returns
  HTTP 400 with per-field errors, never a stack trace.
- Logs never include balances, owner names, or full account ids.

## API

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/accounts` | `{"ownerName","accountType":"CHECKING\|SAVINGS","openingBalance"}` | 201 + account |
| GET | `/api/accounts` | — | list of accounts |
| GET | `/api/accounts/{id}` | — | account, or 404 |
| POST | `/api/accounts/{id}/deposit` | `{"amount","memo?"}` | updated account |
| POST | `/api/accounts/{id}/withdraw` | `{"amount","memo?"}` | updated account, or 422 |
| POST | `/api/accounts/{id}/transfer` | `{"toAccountId","amount","idempotencyKey?"}` | source account |
| GET | `/api/accounts/{id}/transactions` | — | transaction history |
| GET | `/api/accounts/{id}/transactions/paged?page=0&size=20` | — | one page: `{content, page, size, totalElements, totalPages}`; size 1–100 |
| POST | `/api/dispensing-orders` | `{"orderReference","drugName","doseActivityMbq","quantity","destinationSite","idempotencyKey?"}` | order, status RECEIVED |
| GET | `/api/dispensing-orders/{id}` | — | order, or 404 |
| GET | `/api/dispensing-orders?status=PREPARED` | — | orders, optionally filtered by status |
| POST | `/api/dispensing-orders/{id}/advance` | `{"toStatus":"PREPARED\|QA_RELEASED\|DISPATCHED\|CANCELLED"}` | order at the new status, or 400 |
| GET | `/api/dispensing-orders/{id}/events` | — | the order's events in write order |

Error responses share one shape: `{"status","error","details","timestamp"}`.

Paginated history (`service/AccountService.transactionHistoryPage`) uses an `isEmpty()`
guard for empty accounts and out-of-range pages — an empty page is returned with
`totalElements`/`totalPages`, never null — and validates `page >= 0`, `1 <= size <= 100`
(bad values return 400 through the shared error handler).

## Payment authorization & event outbox (Mastercard R-287313, Dec 4, 2026)

Added for the Mastercard Senior Software Engineer role (Core Payments & Network
Solutions, R-287313, O'Fallon MO): a card-payment authorization lifecycle on top
of the account service — `POST /api/payments/authorize`, `POST
/api/payments/{id}/capture`, `POST /api/payments/{id}/void`, `GET
/api/payments/{id}`, `GET /api/payments/events`.

- Authorize places a hold: the account's available balance (balance minus open
  holds) drops, while the ledger balance is untouched until capture settles it.
- An authorization above the available balance is recorded as DECLINED — a decline
  is a normal business outcome, not an error — and places no hold. A second hold
  counts against the first, so two authorizations cannot overspend the account.
- Replaying an idempotency key returns the original authorization instead of
  placing a second hold. Only an AUTHORIZED payment can be captured or voided.
- Every state change writes an append-only outbox event (`PAYMENT_AUTHORIZED`,
  `PAYMENT_DECLINED`, `PAYMENT_CAPTURED`, `PAYMENT_VOIDED`) in the same step, so a
  downstream consumer can never miss it. The outbox is in-process: it models the
  publish contract a Kafka producer would drain. It is **not** a Kafka deployment
  and this project claims no Kafka broker, JPA persistence, or production payments
  processing — storage is in-memory, amounts are synthetic, and no real payment
  is ever sent.

## Event-log replay (Mastercard R-287313 update, Dec 6, 2026)

Added for the same Senior Software Engineer role: the investigation view the JD's
production-troubleshooting and root-cause-analysis duties ask for. Every outbox
event now carries its `accountId`, and `partitionKey()` returns that account id —
the same ordering contract a Kafka producer gets from a keyed record (same key,
same partition, order preserved), so the log can be drained into a real topic
without changing the event shape. No broker is claimed.

- `GET /api/payments/{id}/events` replays one payment's lifecycle in write order
  (authorize, then capture or void); an unknown payment id returns an empty list.
- `PaymentService.eventsForAccount(accountId)` returns one account's events in
  write order across all of its payments — the "what happened to this account"
  replay for root-cause analysis — without scanning the whole outbox. An unknown
  account returns an empty list.
- A declined authorization still records its event with the account id, so a
  decline is visible in the replay instead of vanishing.

## Card payments & transaction-switch routing

`POST /api/payments/authorize` authorizes a card payment against an account: the
amount is held (available balance drops, ledger balance does not), then
`POST /api/payments/{id}/capture` settles the hold or `POST /api/payments/{id}/void`
releases it. An authorization past the available balance is recorded as `DECLINED`
with reason `INSUFFICIENT_FUNDS` — a decline is a business outcome, not an error.
A repeated idempotency key replays the original authorization instead of placing a
second hold. Every state change writes an append-only outbox event, listed at
`GET /api/payments/events`, modelling the publish contract a Kafka producer would
drain (no broker is claimed).

When a `cardNumber` is supplied, the switch routes first (`switching/SwitchRouter`):
the card BIN names the network — Mastercard 51–55 and 2221–2720, Visa 4, Amex 34/37.
A card whose network is unknown is `DECLINED` with reason `UNSUPPORTED_NETWORK`
before any account is touched. No card number means a local account-level
authorization. The full card number is never logged or stored; only the masked
last four digits are kept on the authorization and returned in the response.
Decision counts by network and status are exposed at
`GET /api/payments/switch/metrics` (for example `{"MASTERCARD":{"AUTHORIZED":2}}`).

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/payments/authorize` | `{"accountId","amount","currency","merchant","cardNumber?","idempotencyKey?"}` | authorization (`AUTHORIZED` / `DECLINED`, with `network`, `maskedPan`, `reason`) |
| POST | `/api/payments/{id}/capture` | — | `CAPTURED` |
| POST | `/api/payments/{id}/void` | — | `VOIDED` |
| GET | `/api/payments/{id}` | — | authorization, or 400 when unknown |
| GET | `/api/payments/events` | — | outbox events in write order |
| GET | `/api/payments/{id}/events` | — | one payment's lifecycle replay, in write order |
| GET | `/api/payments/switch/metrics` | — | decision counts by network and status |

## Cart & checkout (Walgreens Senior Software Engineer, Cart & Checkout, Dec 6, 2026)

Added for the Walgreens Senior Software Engineer, Cart & Checkout role (Deerfield, IL):
a cart-to-order flow on top of the payment service — `POST /api/carts`,
`POST /api/carts/{id}/items`, `GET /api/carts/{id}`, `POST /api/checkout`,
`POST /api/checkout/{id}/capture`, `GET /api/checkout/{id}`.

- A cart holds priced items in one currency; adding the same SKU merges lines
  instead of duplicating them, and the subtotal is BigDecimal at scale 2.
- Checkout authorizes the cart total through `PaymentService`: card payments
  (`CARD`, cardNumber required) route by BIN through the switch, and digital
  wallets (`WALLET`, walletId required) authorize against the account without
  a card number. The order stores only a masked reference — the masked PAN for
  cards, the wallet token's last four characters for wallets.
- A declined authorization records a `PAYMENT_DECLINED` order — a decline is a
  business outcome, not an error — and places no order. An authorized checkout
  places the order (`PLACED`, funds held); capturing it settles the payment and
  marks the order `COMPLETED`. Only a `PLACED` order can be captured.
- Replaying an idempotency key returns the original order instead of charging
  twice; the underlying payment authorization is itself idempotent.
- A checkout with a currency that does not match the cart, an empty cart, a
  CARD checkout without a card number, or a WALLET checkout without a walletId
  is rejected. Storage is in-memory and amounts are synthetic; no real payment
  is ever sent and no Walgreens affiliation is claimed.

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/carts` | `{"currency"}` | cart with empty items and subtotal 0.00 |
| POST | `/api/carts/{id}/items` | `{"sku","name","unitPrice","quantity"}` | cart with updated subtotal |
| GET | `/api/carts/{id}` | — | cart, or 400 when unknown |
| POST | `/api/checkout` | `{"cartId","accountId","currency","paymentMethod","cardNumber?","walletId?","idempotencyKey?"}` | order (`PLACED` / `PAYMENT_DECLINED`) |
| POST | `/api/checkout/{id}/capture` | — | order `COMPLETED` |
| GET | `/api/checkout/{id}` | — | order, or 400 when unknown |

## Digital assets: tokenized deposits, wallets, custody reconciliation (KeyBank Senior Java Developer – Digital Assets, R-43342, Dec 8, 2026)

Added for the KeyBank Senior Java Developer – Digital Assets role (Brooklyn, OH):
a digital-asset lifecycle on top of the account service — `POST
/api/digital-assets/mint`, `POST /api/digital-assets/transfer`, `POST
/api/digital-assets/burn`, `GET /api/digital-assets/{id}`, `GET
/api/digital-assets/wallets/{walletId}/balance`, `GET /api/digital-assets/events`,
`POST /api/digital-assets/reconcile` (`digitalassets/DigitalAssetService`).

- Mint creates a tokenized deposit or stablecoin against a bank account: the
  backing amount is held on the account (available balance drops, ledger
  balance does not), so a token can never exceed the money behind it, and the
  wallet is credited. Burn debits the wallet and releases the hold. A mint
  past the backing account's available balance is recorded as `FAILED` with
  reason `INSUFFICIENT_ACCOUNT_FUNDS` — a failure is a business outcome, not
  an error — and touches neither the wallet nor the account.
- Transfer moves tokens between wallets; a transfer past the wallet balance is
  recorded as `FAILED` with reason `INSUFFICIENT_WALLET_BALANCE`, and a wallet
  cannot transfer to itself. Replaying an idempotency key returns the original
  movement instead of minting, transferring or burning twice.
- Every state change writes an append-only outbox event
  (`DIGITAL_ASSET_MINTED`, `DIGITAL_ASSET_TRANSFERRED`, `DIGITAL_ASSET_BURNED`,
  plus the `*_FAILED` variants) in the same step, keyed by the movement's
  correlation id — the end-to-end transaction identifier the JD asks for, so
  one movement replays across the bank application, the custody provider and
  the wallet layers in write order. `GET /api/digital-assets/events?correlationId=...`
  replays one movement; an unknown correlation id returns an empty list.
- Reconciliation (`POST /api/digital-assets/reconcile`) compares the local
  ledger against a custody provider's statement on correlation id + amount and
  separates the four break types: missing in provider, missing locally, amount
  mismatches, and duplicate correlation ids. `FAILED` movements never left this
  service, so they are excluded from the ledger side.
- The custody provider is a stand-in name (`CUSTODY-PROVIDER-A`), not a live
  integration: no real custody, wallet or blockchain connection exists here,
  and digital-asset provider integration is a stated gap, not a claim. Money is
  `BigDecimal` at scale 2, logs never include amounts, wallet ids, account ids
  or correlation ids, and storage is in-memory with synthetic amounts.

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/digital-assets/mint` | `{"accountId","walletId","assetType":"TOKENIZED_DEPOSIT\|STABLECOIN","amount","currency","idempotencyKey?","correlationId?"}` | movement (`MINTED` / `FAILED`, with `reason`) |
| POST | `/api/digital-assets/transfer` | `{"fromWalletId","toWalletId","assetType","amount","currency","idempotencyKey?","correlationId?"}` | movement (`TRANSFERRED` / `FAILED`) |
| POST | `/api/digital-assets/burn` | `{"walletId","amount","idempotencyKey?","correlationId?"}` | movement (`BURNED` / `FAILED`) |
| GET | `/api/digital-assets/{id}` | — | movement, or 400 when unknown |
| GET | `/api/digital-assets/wallets/{walletId}/balance?assetType=...` | — | wallet balance for that asset type |
| GET | `/api/digital-assets/events?correlationId=...` | — | outbox events in write order, or one movement's replay |
| POST | `/api/digital-assets/reconcile` | `[{"correlationId","amount","status"}]` | `{matched, missingInProvider, missingLocally, amountMismatches, duplicateCorrelationIds, clean}` |

## Field Rewards: advisor points, tiers & batch accrual (Northwestern Mutual Software Engineer II, JR-46456, Milwaukee WI, Dec 9, 2026)

Added for the Northwestern Mutual Software Engineer II role (Field Rewards
technology portfolio, JR-46456): a rewards-points service on top of the
account platform — `POST /api/rewards/accounts`, `POST
/api/rewards/accounts/{id}/earn`, `POST /api/rewards/accounts/{id}/redeem`,
`GET /api/rewards/accounts/{id}`, `GET /api/rewards/accounts/{id}/activities`,
`GET /api/rewards/accounts/{id}/events`, `POST /api/rewards/batch-accrual`
(`rewards/RewardService`, `rewards/RewardAccount`, `rewards/RewardActivity`,
`rewards/RewardEvent`).

- An advisor's rewards account starts at 0 points, BRONZE tier. Tiers are
  derived from the balance: BRONZE below 1,000, SILVER from 1,000 to 4,999,
  GOLD at 5,000 and above. Points are whole numbers, never money.
- Earn and redeem amounts must be positive. Replaying an idempotency key
  returns the original activity instead of moving points twice.
- A redeem past the balance is recorded as DECLINED with reason
  `INSUFFICIENT_POINTS` — a decline is a business outcome, not an error —
  and leaves the balance untouched; the decline stays visible in the
  account's activity history and event log.
- Batch accrual (`POST /api/rewards/batch-accrual`) applies a list of earn
  entries in one call — the JD's batch-processing and data-movement work. A
  bad entry never fails the batch: an unknown account is quarantined as
  `UNKNOWN_ACCOUNT`, non-positive points as `INVALID_POINTS`, and the report
  reconciles (applied + quarantined equals entries received, and
  `totalPointsApplied` equals the points actually added). A duplicate
  idempotency key inside a batch replays the original accrual instead of
  applying points twice.
- Every activity writes an append-only event in the same step, keyed by
  account id so one account's events replay in write order for
  root-cause analysis. Advisor references are de-identified strings; no
  real advisor, client, or rewards data is used, and nothing here claims a
  Northwestern Mutual affiliation or a live rewards system. Storage is
  in-memory; SQL persistence is a stated gap, not a claim — SQL work in the
  resume comes from the LSEG and Community Dreams Foundation roles.

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/rewards/accounts` | `{"advisorReference"}` | account, 0 points, BRONZE |
| GET | `/api/rewards/accounts/{id}` | — | account with balance and tier, or 404 |
| POST | `/api/rewards/accounts/{id}/earn` | `{"points","source","idempotencyKey?"}` | activity `APPLIED` |
| POST | `/api/rewards/accounts/{id}/redeem` | `{"points","source","idempotencyKey?"}` | activity `APPLIED`, or `DECLINED` with reason `INSUFFICIENT_POINTS` |
| GET | `/api/rewards/accounts/{id}/activities` | — | the account's activities in write order |
| GET | `/api/rewards/accounts/{id}/events` | — | the account's events in write order |
| POST | `/api/rewards/batch-accrual` | `{"entries":[{"accountId","points","source","idempotencyKey?"}]}` | `{entriesReceived, applied, quarantined, totalPointsApplied, clean, quarantinedEntries}` |

## Legacy migration & Kafka-style event consumption (CVS Health Senior Software Development Engineer, R0970733, Remote CA, Dec 8, 2026)

Added for the CVS Health Senior Software Development Engineer role (R0970733):
a legacy-to-cloud data migration job with event-driven delivery
(`migration/AccountMigrationService`, `migration/LegacyAccountRecord`,
`migration/MigrationEvent`, `migration/MigrationReport`,
`migration/MigrationEventConsumer`).

- Migration reads legacy core-banking extract lines
  (`legacyId,ownerName,accountType,openingBalance`), validates every field,
  and maps each good row to a new account through the same `AccountService`
  the REST API uses. A bad row never fails the batch: it is quarantined with
  the failing field named (bad type, negative balance, non-numeric amount,
  more than 2 decimal places, wrong field count).
- Reconciliation is part of the report: migrated + quarantined must equal the
  rows read, and the migrated balance total is checked against the balances
  of the accounts actually created — a silent money loss cannot pass as a
  successful migration. Header and blank lines are skipped, not counted.
- Every migrated account emits a versioned `ACCOUNT_MIGRATED` event
  (schema v2, `sourceSystem: LEGACY_CORE`), keyed by account id so a consumer
  reading one key sees that account's events in write order — the same
  contract a keyed Kafka record gives (same key, same partition, order
  preserved). No broker is involved; the event shape is what a real topic
  would carry, and no Kafka deployment is claimed.
- The consumer (`MigrationEventConsumer`) models consumer-group semantics:
  one offset per partition key, in-order processing per key, idempotent
  redelivery (a repeated event id is skipped, not processed twice), and a
  dead-letter queue. Schema evolution: v1 events are upgraded on read
  (sourceSystem defaults to `LEGACY_CORE`); an event with an unknown schema
  version goes to the dead-letter queue with the version named, never guessed
  at. 8 new tests cover migration, quarantine reasons, reconciliation,
  versioned events, offsets, v1 upgrade, duplicate delivery and DLQ.

## API routing & observability layer

Every request passes through two filters, registered in `gateway/GatewayConfig.java`:

- `RequestContextFilter` — echoes an incoming `X-Request-Id` or generates one, returns
  it on the response, records per-route counts and latency in `RequestMetrics`, and logs
  one structured line per request (`method path status latency_ms request_id`) so a defect
  can be traced from a log line back to one request.
- `RateLimitFilter` — a per-client token-bucket limiter (`X-Client-Id` header, or remote
  address when absent). Over the limit it returns HTTP 429 with the same JSON error shape.
  Default 100 requests per client per minute (`app.rate-limit.per-minute`).

Operations endpoints (`ops/OpsController.java`):

| Method | Endpoint | Result |
|---|---|---|
| GET | `/ops/health` | `{"status":"UP"}` — used for deployment validation |
| GET | `/ops/metrics` | total requests, average latency, counts by route and status |

Spring Actuator (`spring-boot-starter-actuator`, exposed in `application.properties`):

| Method | Endpoint | Result |
|---|---|---|
| GET | `/actuator/health` | `{"status":"UP"}` — standard Spring Boot health endpoint |
| GET | `/actuator/info` | application info |

Only `health` and `info` are exposed over HTTP; all other actuator endpoints stay off
(`management.endpoints.web.exposure.include=health,info`).

## Run it

```bash
./run_tests.sh        # builds and runs the full test suite
mvn spring-boot:run   # starts the API on http://localhost:8080
```

Requires Java 17+ and Maven 3.9+.

Example:

```bash
curl -X POST localhost:8080/api/accounts \
  -H 'Content-Type: application/json' \
  -d '{"ownerName":"Ada Lovelace","accountType":"CHECKING","openingBalance":250.00}'
```

## Tests

`mvn test` — 141 tests, all passing:

- `AccountServiceTest` (14 tests): opening-balance rules, deposit/withdraw, overdraft
  rejection with unchanged balance, exact-balance withdrawal, transfer legs and
  balances, overdraft/self-transfer rejection, idempotent replay (money moves once),
  unknown-account handling, a 20-thread concurrent-deposit race that loses no money,
  and paged history: slicing across pages, an empty page for a zero-balance account,
  an empty page past the last page, and rejection of invalid page/size.
- `AccountControllerTest` (10 tests, MockMvc): create/get flow, deposit/withdraw/history
  flow, transfer between accounts, 422 overdraft with error body, 404 unknown account,
  400 validation errors (3 field errors), a rejected zero deposit, the paged-history
  endpoint shape, a 400 for an invalid page size, and Actuator health returning `UP`.
- `RateLimiterTest` (2 tests): capacity is enforced, and limits are per client.
- `GatewayFiltersTest` (4 tests, MockMvc): request-id echo and generation, 429 after the
  per-client limit, health `UP`, and metrics counting requests.
- `PaymentEventLogTest` (5 tests): per-account replay in write order with interleaved
  accounts, per-payment lifecycle replay, empty lists for unknown account/payment,
  partition key equals the account id, and a declined authorization still recorded
  with its account id.
- `PaymentServiceTest` (14 tests): hold/capture/void lifecycle, declines without a hold,
  idempotent replay, state-machine rejections, outbox ordering, plus the switch
  additions: Mastercard routing with masked PAN, unknown-network decline with reason
  `UNSUPPORTED_NETWORK` and no hold, invalid card rejection, and switch metrics
  counted by network and status.
- `PaymentControllerTest` (8 tests, MockMvc): approve-then-capture settles, decline past
  balance, bad currency rejected, outbox listing, Mastercard routing and masking over
  HTTP, unknown-network decline over HTTP, bad card number rejected, and the switch
  metrics endpoint counting a new authorization.
- `SwitchRouterTest` (8 tests): Mastercard BINs (51–55, 2221–2720), Visa, Amex,
  unknown BINs, no-card routes to LOCAL, invalid card numbers rejected, and PAN
  masking showing only the last four digits.
- `CheckoutServiceTest` (16 tests): cart subtotals, same-SKU merge, quantity and
  unknown-cart rejection, card checkout placing an order and holding funds, wallet
  checkout without a card, declines on short funds and unknown networks, idempotent
  replay moving money once, empty-cart / missing-payment-detail / currency-mismatch
  rejection, capture settling a placed order, and capture of a declined order rejected.
- `CheckoutControllerTest` (6 tests, MockMvc): card checkout end to end then capture
  settling the balance, wallet checkout end to end, declined order on short funds,
  invalid quantity rejected, and unknown cart/order returning 400.
- `DigitalAssetServiceTest` (11 tests): mint holding backing funds and crediting the
  wallet, mint failing past the available balance without touching the wallet,
  idempotent mint replay moving money once, transfer moving balances between wallets,
  transfer failing past the wallet balance, self-transfer rejected, burn releasing
  the backing hold and debiting the wallet, burn failing past the wallet balance,
  event replay by correlation id in write order, clean reconciliation, and
  reconciliation separating all four break types.
- `DigitalAssetControllerTest` (3 tests, MockMvc): mint-then-transfer-then-burn end to
  end with wallet balance and event replay over HTTP, invalid mint rejected with
  400, and the reconcile endpoint reporting a clean statement.
- `AccountMigrationServiceTest` (8 tests): migration of valid rows with balance
  reconciliation, quarantine of bad rows with the failing field named, rejection
  of more than 2 decimal places, versioned events keyed by account, migrated
  accounts stored with the right balances, consumer offsets advancing per key,
  v1 event upgrade with duplicate delivery skipped, and unknown schema versions
  dead-lettered with the version named.
- `DispensingOrderServiceTest` (10 tests): order starts RECEIVED, full lifecycle
  to DISPATCHED, stage-skipping and dispatch-before-QA-release rejected with the
  order unchanged, cancel allowed from RECEIVED or PREPARED only, DISPATCHED is
  terminal, idempotent replay creates one order, unknown orders raise not-found,
  events record every transition in order with the order id as partition key,
  and list filters by status.
- `DispensingOrderControllerTest` (6 tests, MockMvc): create then advance through
  the full lifecycle over HTTP, illegal transition returns 400 with the order
  unchanged, unknown order returns 404, five validation errors return 400, the
  events endpoint grows with transitions, and idempotent replay over HTTP returns
  the same order id.
- `RewardServiceTest` (11 tests): new account starts at 0 BRONZE, earn moves the
  tier to SILVER at 1,000 and GOLD at 5,000, idempotent earn replay moves points
  once, redeem reduces the balance, redeem past the balance is declined with
  reason INSUFFICIENT_POINTS and the balance untouched, non-positive points
  rejected, unknown account raises not-found, batch accrual applies all entries
  with totals reconciling, batch accrual quarantines unknown accounts and bad
  points with reasons named and counts reconciling, and events replay in write
  order with the account id as partition key.
- `RewardControllerTest` (5 tests, MockMvc): earn-then-redeem over HTTP with tier
  checks, redeem past the balance returns DECLINED with reason
  INSUFFICIENT_POINTS and the balance unchanged, unknown account returns 404,
  batch accrual over HTTP applies one entry and quarantines two with totals
  reconciling, and a zero-points earn returns 400 with one validation error.

## CI / quality

- `.github/workflows/ci.yml` — GitHub Actions: Java 17, `mvn -B test`, on every push
  and pull request.
- SonarQube is the code-quality gate named in the JD; the build keeps the code
  SonarQube-clean by design (no duplicated money logic, no `double` money, no
  swallowed exceptions, no secrets), and the workflow has a commented SonarQube step
  to enable once a SonarQube server/project key exists.

## AI-assisted engineering

See `docs/ai-assisted-workflow.md` for how Generative AI was used on this project
(structured prompts, generated scaffolding, human review) — the JD asks for practical
experience with AI-assisted coding tools, and this project documents that workflow
instead of only claiming it.

## Layout

```
src/main/java/com/dharma/banking/
  BankingApiApplication.java        # Spring Boot entry point
  model/       Account, Transaction, TransactionType, PaymentAuthorization, PaymentEvent,
               Cart, CartItem, Order
  dto/         CreateAccountRequest, MoneyRequest, TransferRequest,
               AccountResponse, TransactionResponse, ErrorResponse,
               AuthorizePaymentRequest, PaymentResponse,
               AddCartItemRequest, CheckoutRequest, CartResponse, OrderResponse,
               CreateDispensingOrderRequest, AdvanceOrderRequest, DispensingOrderResponse,
               CreateRewardAccountRequest, RewardPointsRequest, RewardAccountResponse,
               RewardActivityResponse, BatchAccrualRequest, BatchAccrualReport
  repository/  AccountRepository (interface) + InMemoryAccountRepository
  service/     AccountService + AccountNotFoundException + InsufficientFundsException
               + PaymentService (authorize / capture / void, idempotency, outbox, switch metrics,
               per-account / per-payment event replay)
               + CheckoutService (carts, checkout, idempotent orders, capture)
  controller/  AccountController + PaymentController + CheckoutController
               + digitalassets/DigitalAssetController
  digitalassets/ DigitalAssetTransfer, DigitalAssetEvent, MintRequest,
               DigitalAssetTransferRequest, BurnRequest, ProviderStatementEntry,
               ReconciliationReport, DigitalAssetResponse, DigitalAssetService
               (mint / transfer / burn, idempotency, correlation, reconciliation)
  migration/   AccountMigrationService, LegacyAccountRecord, MigrationEvent,
               MigrationReport, MigrationEventConsumer
               (legacy extract migration, quarantine, reconciliation, versioned events)
  pharmacy/    DispensingOrder, DispensingOrderEvent, DispensingOrderService,
               DispensingOrderController, DispensingOrderNotFoundException
  rewards/     RewardAccount, RewardActivity, RewardEvent, RewardService,
               RewardController, RewardAccountNotFoundException
               (earn / redeem with tiers, idempotency, declined redeems,
               batch accrual with quarantine + reconciliation, event replay)
  switching/   SwitchRouter (BIN-based network routing, PAN masking)
  exception/   GlobalExceptionHandler (one error shape for every failure)
  gateway/     RequestContextFilter, RateLimitFilter, RateLimiter, RequestMetrics,
               GatewayConfig (request ids, rate limiting, per-route metrics)
  ops/         OpsController (GET /ops/health, GET /ops/metrics)
src/test/java/com/dharma/banking/
  AccountServiceTest.java  AccountControllerTest.java
  PaymentServiceTest.java  PaymentControllerTest.java
  CheckoutServiceTest.java  CheckoutControllerTest.java
  digitalassets/DigitalAssetServiceTest.java  digitalassets/DigitalAssetControllerTest.java
  switching/SwitchRouterTest.java
  gateway/RateLimiterTest.java  gateway/GatewayFiltersTest.java
  pharmacy/DispensingOrderServiceTest.java  pharmacy/DispensingOrderControllerTest.java
  migration/AccountMigrationServiceTest.java
  rewards/RewardServiceTest.java  rewards/RewardControllerTest.java
```

## Resiliency patterns (Frost Bank SWE II, Digital Services, R262438, Dec 10, 2026)

Added for the Frost Bank Software Engineer II – Digital Services role, whose JD
names distributed-system resiliency patterns (Circuit Breaker, Retry, Timeout,
Bulkhead, caching, observability):

- `resilience/CircuitBreaker.java` — opens after a configurable number of
  consecutive downstream failures, fails fast while open (counting rejected
  calls for observability), and allows one half-open trial call after the open
  duration; success closes it and resets the failure count. Clock is injected
  so tests control time.
- `resilience/RetryPolicy.java` — bounded retry with exponential backoff for
  transient failures only; a caller-supplied predicate decides which exceptions
  are retryable, so bad input is never retried. The sleeper is injected so
  tests record delays instead of really sleeping.
- `ResilienceTest` (5 tests) covers open/fail-fast, half-open recovery,
  failure-count reset, backoff sequence, and non-retryable failures.

Synthetic demo code only; no Frost Bank affiliation and no real downstream
system is called.

## Customer-facing content publishing (Hilton req 234535, Dec 10, 2026)

Added for the Hilton Senior Software Engineer Java Full Stack role (Software
Engineering Content team, Hilton.com): `content/ContentService` implements a
CMS-style draft -> publish workflow with slug validation, version increments
on every save, published-only reads (drafts never leak to readers), and a TTL
read cache invalidated on publish so readers see the new version immediately.
Covered by `ContentServiceTest` (6 tests).

## Legal Technology: contract lifecycle, intelligence search & anomaly checks (Visa Software Engineer Junior Level, REF090648W, Dec 11, 2026)

Added for the Visa Software Engineer (Junior Level) role in Corporate IT Legal
Technology (Foster City, CA), whose portfolio covers Contract Lifecycle
Management, Contract Intelligence and Search, Legal AI, and workflow
automation, built with Java/J2EE, Spring Boot, RESTful APIs, microservices,
and Generative AI. The `legal/` module implements that shape locally:

- `POST /api/legal-contracts` — idempotent contract intake (replaying a key
  returns the original contract); contracts carry only a de-identified matter
  reference and synthetic clauses, never a real counterparty or document.
- Workflow automation: `DRAFT -> IN_REVIEW -> APPROVED -> EXECUTED`, with
  `TERMINATED` allowed from `APPROVED` or `EXECUTED` only; illegal moves
  return HTTP 400 and every transition writes an append-only audit event
  (`GET /api/legal-contracts/{id}/events`).
- `GET /api/legal-contracts/search?q=...&limit=...` — contract intelligence
  search ranking clauses by query-term frequency (heading matches count
  double). This is a deterministic local stand-in for the embeddings / RAG
  retrieval a production Legal AI service would use; no LLM or embedding
  model is called, and no production Legal AI experience is claimed.
- `GET /api/legal-contracts/{id}/anomalies` — anomaly detection flagging
  missing required clause families (confidentiality, termination, governing
  law, liability) by name before approval.
- Validation on every write (blank matter reference, missing clauses return
  HTTP 400 with per-field errors); unknown contracts return HTTP 404 in the
  shared error shape. Logs never include clause text or matter references.

Covered by `LegalContractServiceTest` (12 tests) and
`LegalContractControllerTest` (6 tests, MockMvc). Synthetic demo code only;
no Visa affiliation and no real legal data or system is used.

## Enterprise service-request guard (Morgan Stanley JR037440, Dec 12, 2026)

Added for the Morgan Stanley Associate, Software Engineer role (JR037440,
Alpharetta GA), whose JD names Java, Java EE, Spring Boot, SOAP/REST
WebServices, and Kerberos / OAuth2 / SiteMinder / SPNEGO security. The
`enterprise/` package models the request-shape checks such a service runs
before business logic: `POST /api/enterprise/access-check` requires an
`X-Principal` header in Kerberos-style `user@REALM` form, an OAuth2-style
`Authorization: Bearer` token carrying an expiry and scopes, and an
`X-Correlation-Id` UUID. Missing/malformed/expired credentials return 401; a
valid token without the required scope returns 403. Every decision is
appended to an audit log (`GET /api/enterprise/access-events`) keyed by
correlation id, and the token itself is never stored.

Honest scope: this is not a Kerberos, SPNEGO, SiteMinder or OAuth2
implementation — no ticket validation, no token signature check, no identity
provider, no SOAP endpoint, no Angular front end, no DB2/Hibernate
persistence (storage stays in-memory). The demo token format is
`Bearer demo.<expiryEpochSeconds>.<scope,scope>` so expiry and scope logic
are unit-testable without secrets. All data is synthetic; there is no Morgan
Stanley affiliation.

## Daily banking report (Charles Schwab Jr. Java Developer 2026-135574, Dec 18, 2026)

Added for the Schwab Banking Technology role: `GET /api/reports/daily-banking`
returns a de-identified aggregate report across accounts — account and transaction
counts, total ledger balance, funds held by open authorizations, available balance,
and the same balance totals grouped by account type. Owner names, account ids, and
transaction memos are never included. Money remains `BigDecimal` at scale 2.
Covered by 4 new JUnit tests in `DailyBankingReportServiceTest`. All data remains
synthetic; no Schwab affiliation or production banking system is claimed.

## Insurance bundle quotes (GEICO GIA Platform, Dec 20, 2026)

Added a synthetic partner-bundle module (`gia/`, `POST /api/gia/bundles`) that
normalizes carrier/product quotes into one bundle, rejects duplicate
carrier-product pairs, non-positive premiums and non-QUOTED statuses, totals
accepted monthly premiums with `BigDecimal`, replays idempotency keys, and
exposes status metrics. All data is synthetic; no GEICO system, carrier feed,
policy data, Azure deployment or production on-call is claimed.

## Commerce products / pricing / inventory (Disney SWE 10167221, Dec 27, 2026)

`commerce/CommerceCatalogService` models a scalable commerce web-service slice:
product catalog lookup, price quotes with tax (BigDecimal, cents), inventory
reservation/release with idempotency keys so retries never double-decrement,
rejected-reservation counting, and run-quality metrics for production
monitoring. 10 unit tests cover quoting, reservation, idempotency, release,
sold-out filtering, validation, and metrics. Synthetic in-memory data only;
no MongoDB, GraphQL/Graph DB, Splunk, AppDynamics, OTEL, or Grafana is claimed.

## HR service requests (Northwestern Mutual SWE II JR-46382, Dec 29, 2026)

Synthetic HR engineering module (`hr/HrServiceRequestService`): employee service
requests with a ServiceNow-style lifecycle NEW -> IN_PROGRESS -> RESOLVED -> CLOSED,
idempotent intake, SLA breach flags while open, category filtering, and append-only
audit events. Demo data only; no real employee data.

## Insurance claims module (Aflac SWE II Java/React, Dec 31, 2026)
Synthetic insurance claims REST API: `POST /api/claims` (Idempotency-Key supported), `GET /api/claims?memberId=`, `GET /api/claims/{id}`, `POST /api/claims/{id}/advance?status=`. Guarded lifecycle SUBMITTED -> IN_REVIEW -> APPROVED/DENIED -> PAID, invalid transitions rejected, append-only audit events. JUnit tests in `ClaimServiceTest`. All data synthetic; no real policy/member data.

## Lending task automation (MeridianLink SWE II Java, Jan 2, 2027)
Synthetic task-automation slice (`lending/LendingTaskAutomationService`): ordered
lending steps credit check -> compliance screening -> human review -> decision,
guarded transitions, idempotent start/step completion, bounded retries (3) with
failure recovery to a review queue, and append-only audit events. JUnit tests in
`LendingTaskAutomationServiceTest`. All data synthetic; no Temporal, Camunda,
Conductor, Quartz, AWS Step Functions, visual designer, or real lending data claimed.
