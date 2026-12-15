"""Stablecoin/crypto revenue forecast (synthetic, seeded).

Driver model: monthly volume x take rate x active share, with growth,
scenario bands, variance vs actuals, and sensitivity. No real data.
"""
from dataclasses import dataclass

@dataclass
class Month:
    volume: float; take_bps: float; active_share: float
    @property
    def revenue(self): return self.volume * self.take_bps/10000 * self.active_share

def forecast(base_volume, growth, take_bps, active_share, months=12):
    return [Month(base_volume*(1+growth)**i, take_bps, active_share) for i in range(months)]

def total(rows): return sum(r.revenue for r in rows)

def scenarios(base_volume=2_000_000_000, take_bps=25, active_share=0.6):
    return {k: total(forecast(base_volume, g, take_bps, active_share))
            for k,g in [("downside",0.01),("base",0.04),("upside",0.08)]}

def variance(actual, fcst):
    return {"variance": actual-fcst, "variance_pct": (actual-fcst)/fcst if fcst else 0.0}

def sensitivity(base_volume=2_000_000_000, growth=0.04, take_bps=25, active_share=0.6):
    base=total(forecast(base_volume,growth,take_bps,active_share))
    return {
      "volume_+10pct": total(forecast(base_volume*1.1,growth,take_bps,active_share))-base,
      "take_+5bps": total(forecast(base_volume,growth,take_bps+5,active_share))-base,
      "growth_+1pt": total(forecast(base_volume,growth+0.01,take_bps,active_share))-base,
      "active_+5pt": total(forecast(base_volume,growth,take_bps,active_share+0.05))-base,
    }

if __name__=="__main__":
    print(scenarios()); print(sensitivity())
