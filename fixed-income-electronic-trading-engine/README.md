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

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python -m pytest tests -q         # 45 tests, all passing
python run_demo.py
```

## Files

- `fi_trading/` — `instruments.py`, `market_data.py`, `order_book.py`,
  `rfq.py`, `oms.py`, `execution.py`, `surveillance.py`, `__init__.py`
- `tests/` — 8 test modules, 45 tests
- `README.md`, `requirements.txt`, `run_demo.py`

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
