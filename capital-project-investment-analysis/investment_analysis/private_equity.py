"""Private-equity fund monitoring on synthetic data: pacing, TVPI/DPI, IRR."""
from dataclasses import dataclass
from .cashflows import irr

@dataclass(frozen=True)
class Fund:
    name: str; strategy: str; commitment: float
    calls: tuple[float, ...]; distributions: tuple[float, ...]; nav: float
    @property
    def paid_in(self): return sum(self.calls)
    @property
    def distributed(self): return sum(self.distributions)
    @property
    def unfunded(self): return self.commitment - self.paid_in
    @property
    def dpi(self): return self.distributed / self.paid_in if self.paid_in else 0.0
    @property
    def tvpi(self): return (self.distributed + self.nav) / self.paid_in if self.paid_in else 0.0
    @property
    def rvpi(self): return self.nav / self.paid_in if self.paid_in else 0.0

def fund_irr(fund: Fund) -> float:
    flows = [-c for c in fund.calls]
    for i, d in enumerate(fund.distributions):
        if i < len(flows): flows[i] += d
        else: flows.append(d)
    if flows: flows[-1] += fund.nav
    return irr(flows)

def portfolio_summary(funds):
    paid = sum(f.paid_in for f in funds); dist = sum(f.distributed for f in funds)
    nav = sum(f.nav for f in funds); commit = sum(f.commitment for f in funds)
    by_strategy = {}
    for f in funds: by_strategy[f.strategy] = by_strategy.get(f.strategy, 0.0) + f.nav
    return {"commitment": commit, "paid_in": paid, "unfunded": commit-paid,
            "distributed": dist, "nav": nav, "dpi": dist/paid if paid else 0.0,
            "tvpi": (dist+nav)/paid if paid else 0.0,
            "nav_by_strategy": by_strategy,
            "watchlist": [f.name for f in funds if f.tvpi < 1.0]}

def pacing_gap(current_nav: float, target_nav: float, annual_calls: float, annual_distributions: float, years: int = 3):
    projected = current_nav + years*(annual_calls-annual_distributions)
    return {"projected_nav": projected, "gap_to_target": target_nav-projected}

def sample_funds():
    return [Fund("Alpha Buyout III","Buyout",100,(30,25,20),(0,10,18),62),
            Fund("Beta Growth II","Growth",60,(20,18,12),(0,4,9),45),
            Fund("Gamma Special Situations","Special Situations",40,(15,12,8),(0,2,5),26)]
