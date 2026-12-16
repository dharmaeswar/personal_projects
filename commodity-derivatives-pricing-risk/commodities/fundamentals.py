"""Clean-products / renewables fundamental balance analytics.

Synthetic model for a Fundamental Trading Analyst role: global
supply-demand balances, inventory days-of-cover, flow/arbitrage netbacks,
vessel/fleet utilization, and renewables margin arithmetic. All inputs
are caller-supplied synthetic numbers; no real market, vessel, or
Marathon data is used or claimed, and no trading advice is produced.
"""

def supply_demand_balance(production, imports, demand, exports, opening_inventory):
    """One-period balance; closing inventory and surplus/deficit."""
    if min(production, imports, demand, exports, opening_inventory) < 0:
        raise ValueError("volumes must be non-negative")
    supply = production + imports + opening_inventory
    closing = supply - demand - exports
    return {"total_supply": supply, "closing_inventory": closing,
            "balance": production + imports - demand - exports,
            "stock_draw": opening_inventory - closing}

def days_of_cover(inventory, daily_demand):
    if daily_demand <= 0: raise ValueError("daily_demand must be positive")
    return inventory / daily_demand

def inventory_signal(inventory, daily_demand, low_days=20, high_days=35):
    cover = days_of_cover(inventory, daily_demand)
    signal = "tight" if cover < low_days else "comfortable" if cover > high_days else "balanced"
    return {"days_of_cover": round(cover, 2), "signal": signal}

def arbitrage_netback(dest_price, origin_price, freight, fees=0.0):
    """Per-unit margin moving product origin -> destination."""
    margin = dest_price - origin_price - freight - fees
    return {"margin_per_unit": round(margin, 4), "open": margin > 0}

def fleet_utilization(loaded_days, ballast_days, idle_days):
    total = loaded_days + ballast_days + idle_days
    if total <= 0: raise ValueError("total days must be positive")
    return {"utilization": round(loaded_days / total, 4),
            "idle_rate": round(idle_days / total, 4)}

def renewables_margin(product_price, feedstock_cost, credit_value, opex=0.0):
    """Synthetic per-unit margin incl. a caller-supplied credit value."""
    margin = product_price + credit_value - feedstock_cost - opex
    return {"margin_per_unit": round(margin, 4), "positive": margin > 0}

def market_update(region, balance, signal, netback):
    """Plain-language one-line update for trading/scheduling readers."""
    direction = "surplus" if balance["balance"] >= 0 else "deficit"
    arb = "open" if netback["open"] else "closed"
    return (f"{region}: {direction} balance {balance['balance']:+.1f}, "
            f"inventory {signal['signal']} at {signal['days_of_cover']} days cover, "
            f"arbitrage {arb} ({netback['margin_per_unit']:+.2f}/unit).")
