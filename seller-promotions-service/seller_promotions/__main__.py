"""Demo: seed three sellers, run promotions, price orders, run a pilot experiment.

Run:  python -m seller_promotions
      python -m seller_promotions serve   (start the HTTP API on :8000)
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .api import run as run_api
from .experiments import Experiment
from .promotions import Promotion, PromotionKind
from .service import SellerPromotionsService


def demo() -> dict:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=1)
    end = now + timedelta(days=7)
    service = SellerPromotionsService()

    service.create_promotion(
        Promotion(
            id="promo-weekend-20",
            seller_id="shop-maple",
            name="Weekend Sale — 20% off everything",
            kind=PromotionKind.SALE_EVENT,
            discount_pct=Decimal("20"),
            starts_at=start,
            ends_at=end,
        )
    )
    service.create_promotion(
        Promotion(
            id="promo-thankyou-10",
            seller_id="shop-maple",
            name="Thank-you code for repeat buyers",
            kind=PromotionKind.PROMO_CODE,
            discount_pct=Decimal("10"),
            starts_at=start,
            ends_at=end,
            code="THANKYOU10",
            min_order_total=Decimal("25"),
            max_uses=100,
        )
    )
    service.create_promotion(
        Promotion(
            id="promo-fav-15",
            seller_id="shop-maple",
            name="15% off for buyers who favourited a listing",
            kind=PromotionKind.TARGETED_OFFER,
            discount_pct=Decimal("15"),
            starts_at=start,
            ends_at=end,
            audience="favourited_no_purchase",
        )
    )

    # A $60 order from a repeat buyer who types the code: 20% sale + 10% code stack.
    priced = service.redeem(
        "shop-maple", Decimal("60.00"), now=now, code="THANKYOU10", audience="repeat_buyers"
    )
    # A $20 order is below the code's $25 minimum, so only the sale applies.
    small = service.redeem("shop-maple", Decimal("20.00"), now=now, code="THANKYOU10")

    # Pilot: new "smart offer timing" feature to 40% of sellers.
    service.create_experiment(
        Experiment(id="exp-offer-timing", name="Smart offer timing", rollout_pct=40)
    )
    enrolled: dict[str, str] = {}
    for i in range(200):
        seller = f"shop-{i:03d}"
        variant = service.enroll("exp-offer-timing", seller)
        enrolled[seller] = variant
        if variant == "treatment" and i % 5 == 0:
            service.convert("exp-offer-timing", seller)
        if variant == "control" and i % 8 == 0:
            service.convert("exp-offer-timing", seller)
    report = service.experiment_report("exp-offer-timing")

    return {
        "promotions": service.list_promotions("shop-maple", now=now),
        "order_60_with_code": {
            "total_discount": str(priced.total_discount),
            "final_total": str(priced.final_total),
            "applied": [a.promotion_id for a in priced.applied],
        },
        "order_20_with_code": {
            "total_discount": str(small.total_discount),
            "final_total": str(small.final_total),
            "applied": [a.promotion_id for a in small.applied],
            "rejected": small.rejected,
        },
        "pilot_enrolled": sum(1 for v in enrolled.values() if v != "not_enrolled"),
        "experiment_report": report,
        "events_logged": len(service.events),
    }


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        run_api()
    else:
        print(json.dumps(demo(), indent=2, default=str))


if __name__ == "__main__":
    main()
