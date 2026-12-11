"""Infrastructure inventory, IPAM and telemetry data-quality checks.

Added Dec 10, 2026 for a Cloud Operations & Innovation style SRE role:
internal platforms for infrastructure, network, security and operations
teams, contributing to inventory and IP address management, monitoring
pipelines, operational reporting, and validation of data integrated from
network, security, datacenter and infrastructure systems.

Honest scope: plain-Python models over synthetic records. IPAM here is
CIDR arithmetic and conflict detection, not a production IPAM product;
inventory reconciliation compares two synthetic snapshots; telemetry
validation checks schema, freshness and gaps in synthetic metric points.
No vendor API is called and no real datacenter data is described.
"""
import ipaddress
from dataclasses import dataclass, field


# ---------------------------------------------------------------- IPAM
@dataclass
class Allocation:
    subnet: str          # CIDR, e.g. "10.20.0.0/24"
    owner: str
    purpose: str = ""


class IpamRegistry:
    """Subnet allocations with overlap rejection and utilization reporting."""

    def __init__(self):
        self.allocations = []

    def allocate(self, subnet, owner, purpose=""):
        net = ipaddress.ip_network(subnet, strict=False)
        for existing in self.allocations:
            other = ipaddress.ip_network(existing.subnet)
            if net.overlaps(other):
                raise ValueError(
                    f"{net} overlaps {other} owned by {existing.owner}")
        alloc = Allocation(str(net), owner, purpose)
        self.allocations.append(alloc)
        return alloc

    def find_free(self, parent, prefixlen):
        """First free child subnet of `parent` at `prefixlen`, or None."""
        parent_net = ipaddress.ip_network(parent, strict=False)
        taken = [ipaddress.ip_network(a.subnet) for a in self.allocations]
        for child in parent_net.subnets(new_prefix=prefixlen):
            if not any(child.overlaps(t) for t in taken):
                return str(child)
        return None

    def utilization(self, parent):
        """Share of the parent block covered by allocations (0..1)."""
        parent_net = ipaddress.ip_network(parent, strict=False)
        used = sum(ipaddress.ip_network(a.subnet).num_addresses
                   for a in self.allocations
                   if ipaddress.ip_network(a.subnet).subnet_of(parent_net))
        return used / parent_net.num_addresses if parent_net.num_addresses else 0.0

    def conflicts(self, candidate_subnets):
        """Candidate CIDRs that would clash with existing allocations."""
        out = []
        for cand in candidate_subnets:
            net = ipaddress.ip_network(cand, strict=False)
            for existing in self.allocations:
                if net.overlaps(ipaddress.ip_network(existing.subnet)):
                    out.append((str(net), existing.subnet, existing.owner))
                    break
        return out


# ------------------------------------------------------- inventory recon
@dataclass(frozen=True)
class Asset:
    asset_id: str
    hostname: str
    datacenter: str
    role: str            # e.g. compute / network / security
    last_seen_minute: int


def reconcile_inventory(expected, observed, now_minute, stale_after=1440):
    """Compare expected inventory vs observed scan.

    Returns missing (expected, not seen), unexpected (seen, not expected)
    and stale (seen, but last_seen older than stale_after minutes) lists,
    each sorted by asset_id for a stable operational report.
    """
    exp = {a.asset_id: a for a in expected}
    obs = {a.asset_id: a for a in observed}
    missing = sorted(set(exp) - set(obs))
    unexpected = sorted(set(obs) - set(exp))
    stale = sorted(aid for aid, a in obs.items()
                   if now_minute - a.last_seen_minute > stale_after)
    mismatched = sorted(
        aid for aid in set(exp) & set(obs)
        if exp[aid].datacenter != obs[aid].datacenter
        or exp[aid].role != obs[aid].role)
    return {"missing": missing, "unexpected": unexpected,
            "stale": stale, "mismatched": mismatched,
            "matched": len(set(exp) & set(obs)) - len(mismatched)}


# ------------------------------------------------- telemetry data quality
@dataclass(frozen=True)
class MetricPoint:
    minute: int
    source: str          # network / security / datacenter / infra
    metric: str
    value: float


def validate_telemetry(points, now_minute, max_age=15, expected_sources=()):
    """Data-quality checks over integrated infrastructure telemetry.

    Flags stale sources (newest point older than max_age minutes),
    missing expected sources, negative values on count-style metrics,
    and minute gaps inside a source/metric series. Returns a report dict
    a dashboard or runbook can render directly.
    """
    by_series = {}
    for p in points:
        by_series.setdefault((p.source, p.metric), []).append(p)
    stale, gaps, invalid = [], [], []
    seen_sources = {p.source for p in points}
    for (source, metric), series in sorted(by_series.items()):
        series = sorted(series, key=lambda p: p.minute)
        if now_minute - series[-1].minute > max_age:
            stale.append(f"{source}/{metric}")
        minutes = {p.minute for p in series}
        missing_minutes = [m for m in range(series[0].minute,
                                            series[-1].minute + 1)
                           if m not in minutes]
        if missing_minutes:
            gaps.append({"series": f"{source}/{metric}",
                         "missing_minutes": missing_minutes})
        for p in series:
            if metric.endswith("_count") and p.value < 0:
                invalid.append(f"{source}/{metric}@{p.minute}={p.value}")
    return {"stale_series": stale,
            "missing_sources": sorted(set(expected_sources) - seen_sources),
            "gaps": gaps, "invalid_values": invalid,
            "points_checked": len(points)}


def recurring_failures(check_results, min_occurrences=3):
    """Health-check names failing at least min_occurrences times.

    check_results: iterable of (minute, check_name, passed) tuples.
    Surfaces the recurring failures an SRE would turn into a runbook
    entry or an automation fix instead of re-triaging by hand.
    """
    counts = {}
    for _minute, name, passed in check_results:
        if not passed:
            counts[name] = counts.get(name, 0) + 1
    return sorted((name, n) for name, n in counts.items()
                  if n >= min_occurrences)


def health_summary(check_results):
    """Per-check pass rate for an operational dashboard."""
    totals, passes = {}, {}
    for _minute, name, passed in check_results:
        totals[name] = totals.get(name, 0) + 1
        passes[name] = passes.get(name, 0) + (1 if passed else 0)
    return {name: round(passes[name] / totals[name], 4)
            for name in sorted(totals)}
