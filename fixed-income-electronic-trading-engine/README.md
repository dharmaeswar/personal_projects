# Fixed-Income Electronic Trading Engine

A dependency-free Python engine modelling the pieces of a dealer
electronic-trading stack for fixed income: price streaming, a central
limit order book, an RFQ workflow, order management with
straight-through processing, execution analytics and trade
surveillance checks.

Built for the Societe Generale — Fixed Income Electronic Trading
Programmer Analyst application (Ref 26000D8N, New York, Nov 2026):
the JD's core stack is price streaming, RFQ workflows, OMS and
straight-through processing of electronic trades across US Linear
Rates, US Treasuries, LATAM and FX desks, interfacing with Bloomberg,
Tradeweb and BrokerTec.

**All data is synthetic and seeded deterministically.** No real market
data, prices or positions are used, and nothing here is a claim about
any real institution. The engine is written in Python (standard
library only); the JD's production stack is C#/.NET, which is flagged
as a gap in the application notes — this project demonstrates the
trading-domain logic (matching, RFQ, OMS/STP, execution analytics)
in the language the author uses daily.

## What it does

- **Price streaming** (`fi_trading/market_data.py`) — per-symbol latest
  quote, mid price, spread in basis points; crossed quotes and
  out-of-order sequence numbers are rejected; quotes older than the
  staleness threshold are flagged.
- **Order book** (`fi_trading/order_book.py`) — central limit order book
  with price-time priority matching at the resting order's price,
  partial fills, market orders, cancel, and aggregated depth by price
  level.
- **RFQ workflow** (`fi_trading/rfq.py`) — dealer-to-client and
  inter-dealer RFQs: dealers quote before expiry, the best quote wins
  (lowest ask on a client buy, highest bid on a client sell), late or
  short-quantity quotes are rejected.
- **OMS + STP** (`fi_trading/oms.py`) — order lifecycle
  (NEW → PARTIALLY_FILLED → FILLED / CANCELLED / REJECTED), fill
  validation, trade capture into allocations, and an append-only
  audit trail.
- **Execution analytics** (`fi_trading/execution.py`) — effective
  spread, VWAP slippage (signed so positive is always worse for the
  trader), fill rate.
- **Surveillance** (`fi_trading/surveillance.py`) — fat-finger price and
  size checks, stale-quote flags, self-trade and wash-trade
  candidates. Thresholds are parameters, not hard-coded market facts.
- **Instruments** (`fi_trading/instruments.py`) — seeded desk universe:
  US Treasuries (2Y/5Y/10Y/30Y), SOFR 3M swap, Brazil 5Y local bond,
  with tick-size validation and accrued-interest math.
- **FIX protocol** (`fi_trading/fix.py`) — FIX 4.4 NewOrderSingle (35=D),
  ExecutionReport (35=8) and OrderCancelRequest (35=F) with BodyLength
  and CheckSum computed per spec; a `FIXSession` tracks outgoing and
  incoming sequence numbers and raises on a checksum failure or a
  sequence gap instead of silently skipping a missed fill.
- **Pre-trade checks** (`fi_trading/pretrade.py`) — the gate every order
  passes before the book or a venue: duplicate client order id,
  restricted symbols, quantity and notional caps, and a price collar
  against the arrival mid. A rejected order is never sent and its id
  is not recorded, so a corrected resubmission can reuse it.
- **Execution quality** (`fi_trading/execution_quality.py`) — slippage
  against the arrival mid (signed so positive is always worse for the
  trader), breach alerts above a threshold, fill rate, and a per-algo
  ranking (TWAP / VWAP / LIMIT) so the router can pick the best algo
  for the next slice.
- **Credit research** (`fi_trading/credit_research.py`) — spread
  histories per issuer, one-step change, mean/volatility, change
  z-score, widening and stress flags, and relative value vs the
  sector peer median (CHEAP / FAIR / RICH labels).
- **Grounded retrieval** (`fi_trading/research_retrieval.py`) — a
  deterministic TF-IDF index over seeded credit research notes plus
  an agent-style brief builder: it retrieves the top notes for a
  question and only states claims that cite a retrieved note, saying
  "insufficient evidence" when nothing is close enough. No live LLM
  is called; this is a stand-in for the retrieval/agent workflow.

Extended Nov 29, 2026 for the TIAA (Nuveen) — Trade Engineer,
Brooklyn Direct Indexing application (Req R260600509): the JD's
execution services, FIX venue integration, pre/post-trade checks,
order generation and algo selection map onto the three new modules
above; the existing order book, OMS/STP and reconciliation-adjacent
surveillance cover the rest of the workflow. C# and Rust are the JD's
production languages and are gaps in the author's record — this
project demonstrates the trading-domain logic in Python, the language
the author uses daily.

Extended Dec 6, 2026 for the UBS — Senior Quantitative Researcher
(Data & AI), Principal Flow Trading application (Ref 343798BR, New
York): the JD's front-office quant research + AI brief maps onto two
new modules — credit spread research (`credit_research.py`) and
grounded retrieval over research notes (`research_retrieval.py`) —
built on the existing FI trading, execution analytics and RFQ
modules. KDB+/q and production LLM/agent systems are the JD's
requirements and are gaps in the author's record — the retrieval
module is a deterministic TF-IDF stand-in, not a production LLM
system, and front-office credit trading experience is not claimed.

## Demo result (seed 7)

```bash
python run_demo.py
```

- 6 symbols streaming; RFQ-001 (client buys 25mm UST-10Y): 3 dealer
  quotes, Dealer-B wins at 97.47.
- Order book: resting asks 97.48 (10mm) and 97.52 (15mm); a buy of
  20mm at 97.52 fills 10 @ 97.48 and 10 @ 97.52.
- OMS: order O-004 FILLED, 2 allocations, 3 audit events.
- Execution analytics: 2 fills, average effective spread 4.103 bps,
  average VWAP slippage 0.0 bps.
- Surveillance: 3 findings — FAT_FINGER_PRICE (110.00 vs reference
  97.50, 1282.1 bps), STALE_QUOTE (UST-2Y, 12000 ms), SELF_TRADE.
- FIX + pre-trade: order C-100 passes the gate, is sent as
  NewOrderSingle (35=D, seq 1), and the ExecutionReport comes back
  filled (OrdStatus 2, 20 of 20 filled).
- Execution quality: 3 fills, average slippage 5.47 bps, 1 breach
  above the 10 bps threshold (LIMIT fill at 10.26 bps), best algo TWAP.

## Credit research demo result

```bash
python run_credit_research_demo.py
```

- 10 issuers across 5 sectors; HY-EN-5Y latest 430 bps (+12 bps,
  stress YES), HY-RET-5Y latest 492 bps (+7 bps, stress YES);
  IG-TECH-5Y latest 94 bps, no stress flag.
- Relative value vs sector peer median: HY-EN-5Y CHEAP (+30.00 bps),
  HY-RET-5Y CHEAP (+32.00 bps), IG-FIN-5Y FAIR (-5.00 bps).
- Retrieval brief for "high yield energy spreads stress liquidity":
  top note CR-02 (score 0.526), all 3 claims cited from retrieved
  notes; an unrelated question returns insufficient evidence.

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python -m pytest tests -q         # 86 tests, all passing
python run_demo.py
python run_credit_research_demo.py
```

## Files

- `fi_trading/` — `instruments.py`, `market_data.py`, `order_book.py`,
  `rfq.py`, `oms.py`, `execution.py`, `surveillance.py`, `fix.py`,
  `pretrade.py`, `execution_quality.py`, `credit_research.py`,
  `research_retrieval.py`, `__init__.py`
- `tests/` — 13 test modules, 86 tests
- `README.md`, `requirements.txt`, `run_demo.py`,
  `run_credit_research_demo.py`

## Honest limits

- Prices are plain floats and quantities are face value in millions;
  no 32nds pricing, day-count or settlement calendars are modelled.
- The feed, book and OMS are in-memory and single-threaded; the JD's
  multithreaded/concurrent-systems requirement is a gap, not a claim.
- No C#/.NET code is included: C#/.NET, MVVM, Dependency Injection
  and Entity Framework are required by the JD and are gaps in the
  author's record — see the application package NOTES.md.
- No live venue connectivity (Bloomberg, Tradeweb, BrokerTec) — the
  engine models the workflows those venues use, on synthetic data.
- FIX is modelled in Python on synthetic messages, not a live venue
  session, and no Rust code is included: Rust and production FIX
  connectivity are gaps in the author's record — see the TIAA
  application package NOTES.md.
- No KDB+/q or time-series database code is included: the retrieval
  and spread modules use in-memory Python structures on synthetic
  data. No live LLM is called: the retrieval module is a
  deterministic TF-IDF stand-in for an LLM/agent workflow, and the
  author has no production LLM/agent deployment on record.

## Corporate-bond TCA update (Dec 15, 2026, Two Sigma Credit QR/Trader 14449)

Added `fi_trading/corporate_bond_tca.py`: implementation shortfall vs
arrival mid (signed, positive = worse), TCA grouped by venue, channel
(voice/electronic) and rating, a 0–100 liquidity score from issue size,
age and quoted spread, and cheapest-first venue ranking. Seeded demo:
6 synthetic trades, mean shortfall 11.92 bps; electronic 10.59 bps vs
voice 14.56 bps; BB trades 23.59 bps vs AA 3.00 bps. 8 new tests;
94 tests pass in the full suite. Synthetic data only — no live bond
trading, voice workflow, or counterparty experience is claimed.

## Trading-application service monitoring update (Dec 16, 2026, Gelber GH4733502006)

Added `fi_trading/service_monitor.py`: heartbeat sequence tracking across
disparate trading services (gap, duplicate and out-of-order detection),
stale-service flags, latency p50/p95 with threshold alerts, and
deduplicated alert records for support visibility. Seeded demo: pricing
shows 1 missed heartbeat plus a 320ms latency alert, orders shows 1
duplicate, risk is stale at 8s. 9 new tests; 103 tests pass in the full
suite. Synthetic data only — no live trading system, inter-process
messaging product, or C# experience is claimed; C# remains a gap.
