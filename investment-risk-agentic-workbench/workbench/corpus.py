"""Seeded investment and risk documents (fictional, synthetic data only).

Every document, company, figure and holding is invented for this demo.
No real fund, issuer, holding or market data is used.
"""

DOCUMENTS = [
    {
        "id": "holdings-2026-q4",
        "title": "Meridian Balanced Fund — Holdings Summary, Q4 2026 (fictional)",
        "kind": "holdings",
        "text": (
            "The Meridian Balanced Fund holds 12 positions with a total portfolio value of "
            "48.6 million dollars. The largest holding is Northgate Rail at 4.8 percent of the "
            "portfolio, followed by Beacon Utilities at 4.4 percent and Harbor Foods at 4.1 "
            "percent. No single holding exceeds the 5 percent single-name limit. The portfolio "
            "is split 58 percent equities and 42 percent bonds. The equity sleeve is spread "
            "across industrials, utilities, consumer staples, technology and healthcare. The "
            "bond sleeve holds investment-grade corporate bonds with an average credit rating "
            "of A minus. Cash is 1.2 percent of the portfolio."
        ),
    },
    {
        "id": "risk-memo-rates",
        "title": "Risk Memo — Interest-Rate Sensitivity, November 2026 (fictional)",
        "kind": "risk",
        "text": (
            "The portfolio modified duration is 5.4 years. A parallel rate rise of 100 basis "
            "points would reduce the portfolio value by about 2.1 percent, or about 1.02 "
            "million dollars. A rate fall of 100 basis points would add about 2.3 percent. "
            "The largest single-name concentration is Northgate Rail at 4.8 percent, inside "
            "the 5 percent single-name limit. The portfolio weighted average yield is 3.8 "
            "percent. Liquidity is adequate: 92 percent of holdings can be sold within three "
            "business days without a material price impact."
        ),
    },
    {
        "id": "market-note-rates",
        "title": "Market Note — Rates and Curve, November 2026 (fictional)",
        "kind": "research",
        "text": (
            "Short rates rose 25 basis points this month while the long end was flat, so the "
            "yield curve flattened. The 2-year yield is 3.9 percent and the 10-year yield is "
            "4.2 percent. Credit spreads widened 12 basis points in industrials and were "
            "unchanged in utilities. The desk expects rates to stay in a range while "
            "inflation data is mixed. Duration remains the main risk driver for the bond "
            "sleeve, and the team is watching the 5-year point of the curve most closely."
        ),
    },
    {
        "id": "rebalance-policy",
        "title": "Rebalancing Policy — Meridian Balanced Fund (fictional)",
        "kind": "policy",
        "text": (
            "A holding is rebalanced when its weight drifts more than 2 percentage points "
            "from its target weight. Rebalance trades above 250000 dollars need a human "
            "approver before they are sent to the desk. Trades below that size are executed "
            "automatically once the agent logs the reason. Every rebalance proposal must cite "
            "the holdings summary and the risk memo. The target equity weight is 60 percent "
            "and the target bond weight is 40 percent. The fund rebalances at most once a month."
        ),
    },
    {
        "id": "factsheet-2026",
        "title": "Meridian Balanced Fund — Factsheet, 2026 (fictional)",
        "kind": "factsheet",
        "text": (
            "The Meridian Balanced Fund aims for steady income and moderate growth with a "
            "balanced mix of equities and investment-grade bonds. Its benchmark is 60 percent "
            "equities and 40 percent bonds. The fund returned 6.4 percent over the past year "
            "against a benchmark return of 6.1 percent. The expense ratio is 0.42 percent. "
            "The fund is managed for long-term investors who want income with lower volatility "
            "than an all-equity portfolio. Past performance is not a guide to future returns."
        ),
    },
    {
        "id": "compliance-note",
        "title": "Compliance Note — Agent Trading Controls (fictional)",
        "kind": "policy",
        "text": (
            "No agent may place a trade on its own. Every proposed trade needs a named human "
            "approver and a written reason, and the approval is stored in the audit log with "
            "the approver name and time. Agents may read holdings, prices and risk data "
            "freely. Client data must not leave the platform. Every tool call is logged with "
            "its inputs, outputs and the scope it ran under. Denied tool calls are logged too."
        ),
    },
]

# Seeded holdings used by the portfolio tools. Weights sum to 98.8 percent;
# the remaining 1.2 percent is cash (see the holdings document).
HOLDINGS = [
    {"ticker": "NGR", "name": "Northgate Rail", "sector": "Industrials", "weight_pct": 4.8, "target_pct": 4.0},
    {"ticker": "BCU", "name": "Beacon Utilities", "sector": "Utilities", "weight_pct": 4.4, "target_pct": 4.0},
    {"ticker": "HBF", "name": "Harbor Foods", "sector": "Consumer Staples", "weight_pct": 4.1, "target_pct": 4.0},
    {"ticker": "ALX", "name": "Alder Tech", "sector": "Technology", "weight_pct": 3.9, "target_pct": 4.0},
    {"ticker": "MDC", "name": "Medcore Health", "sector": "Healthcare", "weight_pct": 3.7, "target_pct": 4.0},
    {"ticker": "PLM", "name": "Palmer Materials", "sector": "Materials", "weight_pct": 3.2, "target_pct": 3.0},
    {"ticker": "CST", "name": "Crestline Energy", "sector": "Energy", "weight_pct": 2.9, "target_pct": 3.0},
    {"ticker": "FNB", "name": "First National Bank", "sector": "Financials", "weight_pct": 2.8, "target_pct": 3.0},
    {"ticker": "TRV", "name": "Traverse Logistics", "sector": "Industrials", "weight_pct": 2.6, "target_pct": 3.0},
    {"ticker": "WTR", "name": "Westwater Renewables", "sector": "Utilities", "weight_pct": 2.4, "target_pct": 3.0},
    {"ticker": "QNT", "name": "Quantum Retail", "sector": "Consumer Discretionary", "weight_pct": 2.2, "target_pct": 2.5},
    {"ticker": "SLR", "name": "Solaris Comms", "sector": "Communication", "weight_pct": 2.0, "target_pct": 2.5},
]

PORTFOLIO_VALUE_USD = 48_600_000
SINGLE_NAME_LIMIT_PCT = 5.0
REBALANCE_DRIFT_PP = 2.0
APPROVAL_THRESHOLD_USD = 250_000
MODIFIED_DURATION_YEARS = 5.4
WEIGHTED_AVG_YIELD_PCT = 3.8
