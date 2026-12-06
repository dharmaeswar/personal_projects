"""Fixed-income electronic trading engine.

A small, dependency-free engine modelling the pieces of a dealer
electronic-trading stack: price streaming, a central limit order book
with price-time priority, an RFQ workflow, order management with
straight-through processing, execution analytics and trade
surveillance checks.

All data is synthetic and seeded. Nothing here is a live market feed
or a production trading system.
"""

from .instruments import DESK_UNIVERSE, FixedIncomeInstrument
from .market_data import Quote, PriceFeed
from .order_book import Order, OrderBook, Trade
from .rfq import RFQ, DealerQuote, RFQWorkflow
from .oms import OMS, OMSOrder, OrderState
from .execution import ExecutionAnalytics, Fill
from .surveillance import Surveillance
from .fix import FIXSession, execution_report, new_order_single, parse_message
from .pretrade import OrderRequest, PreTradeChecks, PreTradeLimits
from .execution_quality import ExecutionQuality, QualityFill
from .credit_research import CreditSpreadSeries, relative_value, seed_credit_universe
from .research_retrieval import RetrievalIndex, build_brief, seed_research_notes

__all__ = [
    "FixedIncomeInstrument",
    "Quote",
    "PriceFeed",
    "Order",
    "OrderBook",
    "Trade",
    "RFQ",
    "DealerQuote",
    "RFQWorkflow",
    "OMS",
    "OMSOrder",
    "OrderState",
    "ExecutionAnalytics",
    "Surveillance",
    "FIXSession",
    "new_order_single",
    "execution_report",
    "parse_message",
    "OrderRequest",
    "PreTradeChecks",
    "PreTradeLimits",
    "ExecutionQuality",
    "QualityFill",
    "CreditSpreadSeries",
    "relative_value",
    "seed_credit_universe",
    "RetrievalIndex",
    "build_brief",
    "seed_research_notes",
]
