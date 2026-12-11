"""Home-energy layer: usage, time-of-use rates, forecasts, automations.

Added Dec 2026 for home-energy software work: turn hourly smart-home
energy data (thermostat, EV charger, solar, home battery) plus utility
time-of-use rates and grid-cleanliness scores into clear insights,
a next-day usage forecast, and automations that shift flexible load
to cheaper, cleaner hours. Synthetic/seeded data only; no real home,
utility, or device data, and no HomeKit/Matter or Swift claim -- this
is the Python data/automation core such a feature would sit on.
"""
from dataclasses import dataclass, field

DEVICES = ("thermostat", "ev_charger", "water_heater", "other")


@dataclass
class HourReading:
    hour: int                     # 0-23, local hour starting
    kwh: float                    # total home consumption that hour
    solar_kwh: float = 0.0        # rooftop solar generated that hour
    by_device: dict = field(default_factory=dict)  # device -> kwh

    def validate(self):
        if not 0 <= self.hour <= 23:
            raise ValueError(f"hour {self.hour} outside 0-23")
        if self.kwh < 0 or self.solar_kwh < 0:
            raise ValueError("energy values cannot be negative")
        for name, v in self.by_device.items():
            if name not in DEVICES:
                raise ValueError(f"unknown device {name}")
            if v < 0:
                raise ValueError(f"{name} energy cannot be negative")
        if sum(self.by_device.values()) > self.kwh + 1e-9:
            raise ValueError("device breakdown exceeds total kwh")
        return self

    @property
    def net_import_kwh(self):
        """Grid import after solar self-consumption; surplus exports."""
        return max(0.0, self.kwh - self.solar_kwh)

    @property
    def solar_export_kwh(self):
        return max(0.0, self.solar_kwh - self.kwh)


@dataclass
class RatePeriod:
    name: str                     # e.g. off_peak / mid_peak / peak
    start_hour: int
    end_hour: int                 # exclusive; may wrap past midnight
    price_per_kwh: float          # dollars
    clean_score: float            # 0-1, share of clean grid generation

    def covers(self, hour):
        if self.start_hour <= self.end_hour:
            return self.start_hour <= hour < self.end_hour
        return hour >= self.start_hour or hour < self.end_hour


# Example time-of-use schedule (illustrative, not a real utility tariff).
DEFAULT_RATES = [
    RatePeriod("off_peak", 0, 7, 0.12, 0.55),
    RatePeriod("mid_peak", 7, 16, 0.22, 0.75),
    RatePeriod("peak", 16, 21, 0.38, 0.35),
    RatePeriod("mid_peak", 21, 24, 0.22, 0.50),
]


def rate_for_hour(hour, rates=DEFAULT_RATES):
    for r in rates:
        if r.covers(hour):
            return r
    raise ValueError(f"no rate period covers hour {hour}")


def summarize_day(readings, rates=DEFAULT_RATES):
    """Totals a home-energy UI would show: use, solar, cost, peak share."""
    readings = [r.validate() for r in readings]
    total = sum(r.kwh for r in readings)
    solar = sum(r.solar_kwh for r in readings)
    net = sum(r.net_import_kwh for r in readings)
    cost = sum(r.net_import_kwh * rate_for_hour(r.hour, rates).price_per_kwh
               for r in readings)
    peak_kwh = sum(r.net_import_kwh for r in readings
                   if rate_for_hour(r.hour, rates).name == "peak")
    by_device = {d: round(sum(r.by_device.get(d, 0.0) for r in readings), 3)
                 for d in DEVICES}
    peak_hour = max(readings, key=lambda r: r.kwh).hour if readings else None
    return {
        "total_kwh": round(total, 3), "solar_kwh": round(solar, 3),
        "net_import_kwh": round(net, 3),
        "solar_export_kwh": round(sum(r.solar_export_kwh for r in readings), 3),
        "cost_usd": round(cost, 2),
        "peak_net_kwh": round(peak_kwh, 3),
        "peak_share": round(peak_kwh / net, 3) if net else 0.0,
        "by_device_kwh": by_device, "peak_hour": peak_hour,
    }


def chart_series(readings, rates=DEFAULT_RATES):
    """Visualization-ready hourly series: use, solar, price, cleanliness."""
    out = []
    for r in sorted((x.validate() for x in readings), key=lambda x: x.hour):
        rate = rate_for_hour(r.hour, rates)
        out.append({"hour": r.hour, "kwh": r.kwh, "solar_kwh": r.solar_kwh,
                    "net_import_kwh": round(r.net_import_kwh, 3),
                    "price_per_kwh": rate.price_per_kwh,
                    "period": rate.name, "clean_score": rate.clean_score})
    return out


def forecast_next_day(history_days):
    """Same-hour mean over past days: a transparent time-series baseline.

    history_days: list of days, each a list of HourReading. Returns
    {hour: forecast_kwh} for hours present in every day used.
    """
    if not history_days:
        raise ValueError("need at least one history day")
    by_hour = {}
    for day in history_days:
        for r in day:
            r.validate()
            by_hour.setdefault(r.hour, []).append(r.kwh)
    return {h: round(sum(v) / len(v), 3) for h, v in sorted(by_hour.items())}


def best_window(duration_hours, rates=DEFAULT_RATES, clean_weight=0.10):
    """Cheapest-and-cleanest contiguous start hour for a flexible load.

    Score per hour = price - clean_weight * clean_score, so a clean
    hour can beat a marginally cheaper dirty one. Window may wrap
    past midnight. Returns (start_hour, avg_price, avg_clean_score).
    """
    if not 1 <= duration_hours <= 24:
        raise ValueError("duration must be 1-24 hours")
    best = None
    for start in range(24):
        hours = [(start + i) % 24 for i in range(duration_hours)]
        rs = [rate_for_hour(h, rates) for h in hours]
        score = sum(r.price_per_kwh - clean_weight * r.clean_score
                    for r in rs) / duration_hours
        cand = (score, start,
                round(sum(r.price_per_kwh for r in rs) / duration_hours, 4),
                round(sum(r.clean_score for r in rs) / duration_hours, 3))
        if best is None or cand < best:
            best = cand
    return best[1], best[2], best[3]


def automation_plan(readings, ev_kwh_needed=0.0, ev_hours=3,
                    battery_kwh=0.0, rates=DEFAULT_RATES):
    """Plain-language automations from today's data and preferences.

    - Charge the EV in the best cheap/clean window; report saving vs
      charging immediately at the peak price.
    - Charge the home battery from solar surplus / off-peak, discharge
      across peak hours; report the peak kWh it can cover.
    - Flag peak-hour thermostat load as a pre-cool / setback candidate.
    """
    s = summarize_day(readings, rates)
    plan = []
    if ev_kwh_needed > 0:
        start, avg_price, clean = best_window(ev_hours, rates)
        peak_price = max(r.price_per_kwh for r in rates)
        plan.append({
            "action": "charge_ev", "start_hour": start,
            "hours": ev_hours, "kwh": ev_kwh_needed,
            "avg_price_per_kwh": avg_price, "avg_clean_score": clean,
            "saving_vs_peak_usd": round(
                ev_kwh_needed * (peak_price - avg_price), 2),
            "reason": (f"Start EV charging at {start:02d}:00: cheapest, "
                       f"cleaner window ({avg_price:.2f}/kWh) instead of "
                       f"peak ({peak_price:.2f}/kWh).")})
    if battery_kwh > 0:
        cover = min(battery_kwh, s["peak_net_kwh"])
        plan.append({
            "action": "battery_peak_discharge", "kwh": round(cover, 3),
            "solar_export_kwh": s["solar_export_kwh"],
            "reason": (f"Discharge {cover:.1f} kWh of battery across peak "
                       f"hours; {s['solar_export_kwh']:.1f} kWh of solar "
                       f"surplus today could charge it first.")})
    peak_thermostat = sum(
        r.by_device.get("thermostat", 0.0) for r in readings
        if rate_for_hour(r.hour, rates).name == "peak")
    if peak_thermostat > 0:
        plan.append({
            "action": "thermostat_peak_setback",
            "peak_thermostat_kwh": round(peak_thermostat, 3),
            "reason": (f"Thermostat used {peak_thermostat:.1f} kWh in peak "
                       f"hours; pre-cooling before 16:00 can shift part "
                       f"of it to cheaper, cleaner mid-peak hours.")})
    return plan


def insights(readings, rates=DEFAULT_RATES):
    """Short user-facing insights, each tied to a computed number."""
    s = summarize_day(readings, rates)
    out = [f"You used {s['total_kwh']:.1f} kWh today; solar covered "
           f"{s['solar_kwh']:.1f} kWh, so grid import was "
           f"{s['net_import_kwh']:.1f} kWh costing ${s['cost_usd']:.2f}."]
    if s["peak_share"] > 0:
        out.append(f"{s['peak_share']:.0%} of grid import fell in peak "
                   f"hours (16:00-21:00), the priciest, least clean window.")
    top = max(s["by_device_kwh"], key=s["by_device_kwh"].get)
    if s["by_device_kwh"][top] > 0:
        out.append(f"Biggest tracked load: {top.replace('_', ' ')} at "
                   f"{s['by_device_kwh'][top]:.1f} kWh.")
    return out
