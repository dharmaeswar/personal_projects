"""Supply-demand balance and pricing experiments for a two-sided
vehicle-sharing marketplace.

The analyst-facing layer a Data Analyst on a car-sharing marketplace
owns: how much guest demand each zone has against how many host cars
are listed, which zones are underserved, what price move the balance
supports, and whether a pricing experiment actually moved booking
conversion.

- ``seed_zone_days`` — 14 seeded days x 5 zones of synthetic
  marketplace activity (listed cars, searches, bookings, price).
- ``compute_balance`` — per-zone utilization, search-to-listing
  ratio, booking conversion, revenue; underserved / oversupplied
  flags.
- ``price_recommendation`` — a rule-based price move per zone from
  the balance numbers, with the reason stated in plain words.
- ``analyze_price_experiment`` — a two-proportion z-test on booking
  conversion for a control / treatment price test, with lift, a 95%
  confidence interval, a p-value, a sample-size adequacy check and a
  sample-ratio-mismatch (SRM) check on the allocation split.
- ``balance_report`` — one-call report: zone table, recommendations,
  experiment readout and the exec summary.

All data is synthetic and seeded in code. No real Turo, host, guest,
trip or price data is used, and nothing here is a claim about any real
company. The experiment math is the standard textbook two-proportion
test; the normal CDF is computed with ``math.erf`` so the module has
no third-party dependency.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


ZONES = ("Downtown", "Airport", "Suburbs", "University", "Waterfront")

# A zone is underserved when guests search far more than hosts list:
# more than 2.5 searches per listed car-day over the window.
UNDERSERVED_SEARCHES_PER_CAR = 2.5
# A zone is oversupplied when fewer than half its listed car-days book.
OVERSUPPLIED_UTILIZATION = 0.50


@dataclass(frozen=True)
class ZoneDayRow:
    """One zone-day of synthetic marketplace activity."""

    zone: str
    day: int
    listed_cars: int
    searches: int
    bookings: int
    avg_daily_price_usd: float
    revenue_usd: float


def seed_zone_days() -> list[ZoneDayRow]:
    """14 seeded days x 5 zones of marketplace activity.

    Demand and supply differ by zone on purpose: Airport runs hot
    (many searches per listed car, near-full utilization), Suburbs
    runs cold (many listed cars, few searches, low utilization),
    Downtown, University and Waterfront sit in between. Bookings are
    demand-driven but can never exceed listed car-days: bookings =
    listed cars x min(0.97, searches-per-car x conversion), so
    utilization stays in [0, 1] and conversion stays honest. Prices
    drift a little day to day. A fixed seed makes every number
    reproducible.
    """
    rng = random.Random(7)
    base = {
        # zone: (listed cars/day, searches/day, price/day, base conversion)
        "Downtown": (400, 900, 68.0, 0.30),
        "Airport": (250, 900, 85.0, 0.30),
        "Suburbs": (500, 600, 55.0, 0.22),
        "University": (300, 700, 48.0, 0.33),
        "Waterfront": (350, 760, 74.0, 0.28),
    }
    rows: list[ZoneDayRow] = []
    for day in range(1, 15):
        weekend = 1.15 if day % 7 in (0, 6) else 1.0
        for zone in ZONES:
            cars, searches, price, conv = base[zone]
            listed = max(1, round(cars * (1 + rng.uniform(-0.08, 0.08))))
            searched = max(1, round(searches * weekend * (1 + rng.uniform(-0.10, 0.10))))
            pressure = searched / listed
            util = min(0.97, pressure * conv * (1 + rng.uniform(-0.05, 0.05)))
            booked = max(0, round(listed * util))
            avg_price = round(price * (1 + rng.uniform(-0.04, 0.04)), 2)
            rows.append(
                ZoneDayRow(
                    zone=zone,
                    day=day,
                    listed_cars=listed,
                    searches=searched,
                    bookings=booked,
                    avg_daily_price_usd=avg_price,
                    revenue_usd=round(booked * avg_price, 2),
                )
            )
    return rows


@dataclass(frozen=True)
class ZoneBalance:
    """Balance numbers for one zone over the seeded window."""

    zone: str
    days: int
    listed_car_days: int
    searches: int
    bookings: int
    utilization: float
    searches_per_car: float
    booking_conversion: float
    avg_daily_price_usd: float
    revenue_usd: float
    status: str


def compute_balance(rows: list[ZoneDayRow]) -> list[ZoneBalance]:
    """Per-zone balance over the rows, sorted worst-served first.

    utilization = bookings / listed car-days (a booked car-day is one
    car booked for one day). searches_per_car = searches / listed
    car-days. booking_conversion = bookings / searches. An empty
    input returns an empty list instead of raising.
    """
    by_zone: dict[str, list[ZoneDayRow]] = {}
    for row in rows:
        by_zone.setdefault(row.zone, []).append(row)
    out: list[ZoneBalance] = []
    for zone, zone_rows in by_zone.items():
        listed = sum(r.listed_cars for r in zone_rows)
        searches = sum(r.searches for r in zone_rows)
        bookings = sum(r.bookings for r in zone_rows)
        revenue = round(sum(r.revenue_usd for r in zone_rows), 2)
        avg_price = (
            round(sum(r.avg_daily_price_usd for r in zone_rows) / len(zone_rows), 2)
            if zone_rows
            else 0.0
        )
        utilization = round(bookings / listed, 4) if listed else 0.0
        searches_per_car = round(searches / listed, 2) if listed else 0.0
        conversion = round(bookings / searches, 4) if searches else 0.0
        if searches_per_car >= UNDERSERVED_SEARCHES_PER_CAR:
            status = "underserved"
        elif utilization < OVERSUPPLIED_UTILIZATION:
            status = "oversupplied"
        else:
            status = "balanced"
        out.append(
            ZoneBalance(
                zone=zone,
                days=len(zone_rows),
                listed_car_days=listed,
                searches=searches,
                bookings=bookings,
                utilization=utilization,
                searches_per_car=searches_per_car,
                booking_conversion=conversion,
                avg_daily_price_usd=avg_price,
                revenue_usd=revenue,
                status=status,
            )
        )
    out.sort(key=lambda b: b.searches_per_car, reverse=True)
    return out


def price_recommendation(balance: ZoneBalance) -> dict:
    """A rule-based price move for one zone, with the reason stated.

    Underserved zones with strong conversion can support a higher
    price; oversupplied zones with weak utilization need a lower
    price to move cars; balanced zones hold. The move is a bounded
    percentage of the current average daily price, never a guess at
    an exact optimal price — that needs a real elasticity estimate.
    """
    if balance.status == "underserved" and balance.booking_conversion >= 0.25:
        change_pct = 7.5
        reason = (
            f"{balance.searches_per_car} searches per listed car and "
            f"{balance.booking_conversion:.1%} conversion: demand exceeds "
            "supply, so a higher price still books."
        )
    elif balance.status == "oversupplied":
        change_pct = -7.5
        reason = (
            f"utilization is {balance.utilization:.1%}: listed cars sit "
            "unbooked, so a lower price should lift bookings."
        )
    else:
        change_pct = 0.0
        reason = "supply and demand are in balance; hold the price."
    new_price = round(balance.avg_daily_price_usd * (1 + change_pct / 100), 2)
    return {
        "zone": balance.zone,
        "status": balance.status,
        "current_avg_price_usd": balance.avg_daily_price_usd,
        "recommended_change_pct": change_pct,
        "recommended_price_usd": new_price,
        "reason": reason,
    }


def _norm_cdf(x: float) -> float:
    """Standard normal CDF via math.erf (stdlib only)."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def required_sample_per_arm(
    baseline_rate: float, mde: float, alpha: float = 0.05, power: float = 0.80
) -> int:
    """Per-arm sample size for a two-proportion test at the given MDE.

    Textbook formula with z_alpha = 1.96 and z_beta = 0.84 for 80%
    power. Returns the ceiling as an int.
    """
    p1 = baseline_rate
    p2 = baseline_rate + mde
    p_bar = (p1 + p2) / 2
    z_alpha = 1.96 if alpha == 0.05 else 1.645
    z_beta = 0.84 if power == 0.80 else 1.28
    var = 2 * p_bar * (1 - p_bar)
    n = ((z_alpha + z_beta) ** 2 * var) / (mde**2)
    return math.ceil(n)


@dataclass(frozen=True)
class ExperimentArm:
    """One arm of a pricing experiment: guests shown, bookings made."""

    name: str
    guests: int
    bookings: int


def analyze_price_experiment(
    control: ExperimentArm,
    treatment: ExperimentArm,
    mde: float = 0.02,
) -> dict:
    """Read out a pricing A/B test on booking conversion.

    Two-proportion z-test with a pooled standard error, lift, a 95%
    confidence interval on the conversion difference, a two-sided
    p-value, a sample-size adequacy check against the MDE, and an SRM
    check on the guest split (chi-square with 1 degree of freedom,
    reported as a p-value). Decision: ship only when the lift is
    positive, significant at 0.05, and the split shows no SRM.
    """
    p_c = control.bookings / control.guests if control.guests else 0.0
    p_t = treatment.bookings / treatment.guests if treatment.guests else 0.0
    diff = p_t - p_c
    pooled = (control.bookings + treatment.bookings) / (
        control.guests + treatment.guests
    )
    pooled_se = math.sqrt(
        pooled * (1 - pooled) * (1 / control.guests + 1 / treatment.guests)
    )
    z_stat = diff / pooled_se if pooled_se else 0.0
    p_value = round(2 * (1 - _norm_cdf(abs(z_stat))), 5)
    unpooled_se = math.sqrt(
        p_c * (1 - p_c) / control.guests + p_t * (1 - p_t) / treatment.guests
    )
    ci_low = round(diff - 1.96 * unpooled_se, 4)
    ci_high = round(diff + 1.96 * unpooled_se, 4)
    required_n = required_sample_per_arm(p_c, mde)
    adequately_powered = min(control.guests, treatment.guests) >= required_n
    # SRM: chi-square on the observed split vs 50/50.
    total = control.guests + treatment.guests
    expected = total / 2
    chi2 = ((control.guests - expected) ** 2 + (treatment.guests - expected) ** 2) / expected
    srm_p = round(2 * (1 - _norm_cdf(math.sqrt(chi2))), 4) if chi2 > 0 else 1.0
    srm_flag = srm_p < 0.001
    significant = p_value < 0.05
    if srm_flag:
        decision = "do not ship: sample-ratio mismatch, check the assignment"
    elif significant and diff > 0 and adequately_powered:
        decision = "ship: positive, significant and adequately powered"
    elif significant and diff > 0:
        decision = "ship with caution: significant but underpowered for the MDE"
    elif significant:
        decision = "do not ship: significant negative lift"
    else:
        decision = "do not ship: no significant lift"
    return {
        "control": {"name": control.name, "guests": control.guests,
                    "bookings": control.bookings,
                    "conversion": round(p_c, 4)},
        "treatment": {"name": treatment.name, "guests": treatment.guests,
                      "bookings": treatment.bookings,
                      "conversion": round(p_t, 4)},
        "lift_pp": round(diff * 100, 2),
        "relative_lift_pct": round(diff / p_c * 100, 2) if p_c else 0.0,
        "z_stat": round(z_stat, 4),
        "p_value": p_value,
        "ci_95_pp": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "significant_at_0.05": significant,
        "required_n_per_arm_for_mde": required_n,
        "adequately_powered": adequately_powered,
        "srm_p_value": srm_p,
        "srm_flag": srm_flag,
        "decision": decision,
    }


def seed_price_experiment() -> tuple[ExperimentArm, ExperimentArm]:
    """Seeded pricing test: control at the current price, treatment
    at +7.5% in the Airport zone, where demand exceeds supply. Both
    arms are sized above the ~9,300 guests per arm the 2pp MDE needs
    at 80% power, so the readout is adequately powered."""
    return (
        ExperimentArm(name="control (current price)", guests=9600, bookings=3648),
        ExperimentArm(name="treatment (+7.5% price)", guests=9580, bookings=3920),
    )


def balance_report(rows: list[ZoneDayRow] | None = None) -> dict:
    """One-call report: zone balance, price moves, experiment readout."""
    rows = rows if rows is not None else seed_zone_days()
    balances = compute_balance(rows)
    recommendations = [price_recommendation(b) for b in balances]
    control, treatment = seed_price_experiment()
    experiment = analyze_price_experiment(control, treatment)
    total_revenue = round(sum(b.revenue_usd for b in balances), 2)
    total_bookings = sum(b.bookings for b in balances)
    underserved = [b.zone for b in balances if b.status == "underserved"]
    oversupplied = [b.zone for b in balances if b.status == "oversupplied"]
    return {
        "window_days": 14,
        "zones": len(balances),
        "total_bookings": total_bookings,
        "total_revenue_usd": total_revenue,
        "zone_balance": [
            {
                "zone": b.zone,
                "listed_car_days": b.listed_car_days,
                "searches": b.searches,
                "bookings": b.bookings,
                "utilization": b.utilization,
                "searches_per_car": b.searches_per_car,
                "booking_conversion": b.booking_conversion,
                "avg_daily_price_usd": b.avg_daily_price_usd,
                "revenue_usd": b.revenue_usd,
                "status": b.status,
            }
            for b in balances
        ],
        "price_recommendations": recommendations,
        "price_experiment": experiment,
        "exec_summary": (
            f"Over 14 seeded days, {total_bookings} bookings earned "
            f"${total_revenue:,.2f}. Underserved zones: "
            f"{', '.join(underserved) or 'none'}. Oversupplied zones: "
            f"{', '.join(oversupplied) or 'none'}. The Airport pricing "
            f"test reads: {experiment['decision']} "
            f"(lift {experiment['lift_pp']}pp, p={experiment['p_value']})."
        ),
    }
