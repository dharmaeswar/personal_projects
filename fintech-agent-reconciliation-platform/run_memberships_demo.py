"""Demo: Commerce Memberships — subs, gifts, Turbo, payout reconciliation.

Run:  python run_memberships_demo.py
Expected: 1 Tier 2 sub, 5 anonymous Tier 1 gifts, 1 Turbo sub, 1 Tier 1
sub; one Tier 1 -> Tier 3 upgrade prorated at $10.00 (15 days left);
November gross $58.92 over 9 charges, creator payout $29.46 at 50%;
payout reconciles 1/1 against the bank line, and a second channel's
payout with no bank line shows up as 1 unmatched break. (The December
renewal is outside the November payout month and is not counted.)
"""

from fintech_agents.memberships import MembershipsService


def main() -> None:
    svc = MembershipsService()  # default 50% creator revenue share
    channel = "cozygames"

    sub, charge = svc.subscribe("viewer-1", channel, "TIER2", "2026-11-01",
                                idempotency_key="demo-sub-1")
    print(f"subscribed {sub.viewer_id} to {sub.plan} "
          f"(${charge.amount_minor / 100:.2f}), renews {sub.renew_date}")

    gifted, gift_charges = svc.gift_subs("viewer-9", channel, "TIER1", 5,
                                         "2026-11-02", anonymous=True)
    print(f"gifted {len(gifted)} anonymous Tier 1 subs "
          f"(${sum(c.amount_minor for c in gift_charges) / 100:.2f} total)")

    turbo, tcharge = svc.subscribe("viewer-2", channel, "TURBO", "2026-11-03",
                                   idempotency_key="demo-turbo-1")
    print(f"subscribed {turbo.viewer_id} to Turbo "
          f"(${tcharge.amount_minor / 100:.2f})")

    renewed = svc.renew(sub.sub_id, "2026-12-01", idempotency_key="demo-ren-1")
    print(f"renewed {sub.sub_id}: ${renewed.amount_minor / 100:.2f}, "
          f"next renews {sub.renew_date}")

    upgrader, _ = svc.subscribe("viewer-3", channel, "TIER1", "2026-11-01",
                                idempotency_key="demo-sub-2")
    adj = svc.change_tier(upgrader.sub_id, "TIER3", "2026-11-16",
                          idempotency_key="demo-prorate-1")
    print(f"tier change TIER1 -> TIER3 with 15 days left: "
          f"prorated ${adj.amount_minor / 100:.2f}")

    payout = svc.monthly_payout(channel, "2026-11", "2026-12-01")
    print(f"November payout for {channel}: gross "
          f"${payout.gross_minor / 100:.2f} over {payout.charge_count} "
          f"charges, creator gets ${payout.creator_share_minor / 100:.2f} "
          f"at 50%, platform keeps ${payout.platform_share_minor / 100:.2f}")

    result = svc.reconcile_payouts([payout], [payout.expected_bank_line])
    print(f"payout reconciliation: {len(result.matches)} matched, "
          f"{len(result.unmatched_ledger)} unmatched, "
          f"{len(result.mismatches)} mismatches "
          f"(match rate {result.match_rate:.0%})")

    # A second channel whose payout never reached the bank: a real break.
    other = MembershipsService()
    other.subscribe("viewer-7", "quietgames", "TIER1", "2026-11-01",
                    idempotency_key="demo-other-1")
    missing = other.monthly_payout("quietgames", "2026-11", "2026-12-01")
    broken = other.reconcile_payouts([missing], [])
    print(f"missing bank payout for quietgames: "
          f"{len(broken.unmatched_ledger)} unmatched ledger entry "
          f"(match rate {broken.match_rate:.0%})")


if __name__ == "__main__":
    main()
