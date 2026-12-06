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

`mvn test` — 82 tests, all passing:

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
               AddCartItemRequest, CheckoutRequest, CartResponse, OrderResponse
  repository/  AccountRepository (interface) + InMemoryAccountRepository
  service/     AccountService + AccountNotFoundException + InsufficientFundsException
               + PaymentService (authorize / capture / void, idempotency, outbox, switch metrics,
               per-account / per-payment event replay)
               + CheckoutService (carts, checkout, idempotent orders, capture)
  controller/  AccountController + PaymentController + CheckoutController
  switching/   SwitchRouter (BIN-based network routing, PAN masking)
  exception/   GlobalExceptionHandler (one error shape for every failure)
  gateway/     RequestContextFilter, RateLimitFilter, RateLimiter, RequestMetrics,
               GatewayConfig (request ids, rate limiting, per-route metrics)
  ops/         OpsController (GET /ops/health, GET /ops/metrics)
src/test/java/com/dharma/banking/
  AccountServiceTest.java  AccountControllerTest.java
  PaymentServiceTest.java  PaymentControllerTest.java
  CheckoutServiceTest.java  CheckoutControllerTest.java
  switching/SwitchRouterTest.java
  gateway/RateLimiterTest.java  gateway/GatewayFiltersTest.java
```
