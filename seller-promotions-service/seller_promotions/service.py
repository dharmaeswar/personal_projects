"""Service layer: the in-memory store plus the operations the API calls.

Every mutation is recorded on an append-only event log (promotion
created, code redeemed, experiment exposure/conversion), so a seller's
promotion history can be replayed and audited. The store is in-memory
on purpose — this is a portfolio service, not a production database —
and the service layer is written so a real store can replace the dicts
without changing the API.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from .experiments import Experiment, assign_variant, summarize_experiment
from .pricing import OrderPricing, apply_promotions
from .promotions import Promotion, PromotionKind, utcnow, validate_promotion


class ServiceError(ValueError):
    pass


class SellerPromotionsService:
    def __init__(self) -> None:
        self.promotions: dict[str, Promotion] = {}
        self.experiments: dict[str, Experiment] = {}
        self.events: list[dict] = []

    def _log(self, kind: str, **fields: object) -> None:
        self.events.append({"kind": kind, "at": utcnow().isoformat(), **fields})

    # --- promotions -----------------------------------------------------
    def create_promotion(self, promo: Promotion) -> Promotion:
        problems = validate_promotion(promo)
        if problems:
            raise ServiceError("; ".join(problems))
        if promo.id in self.promotions:
            raise ServiceError(f"promotion {promo.id} already exists")
        if promo.kind == PromotionKind.PROMO_CODE:
            for existing in self.promotions.values():
                if (
                    existing.kind == PromotionKind.PROMO_CODE
                    and existing.seller_id == promo.seller_id
                    and existing.code == promo.code
                ):
                    raise ServiceError(
                        f"seller {promo.seller_id} already has code {promo.code}"
                    )
        self.promotions[promo.id] = promo
        self._log("promotion_created", promotion_id=promo.id, seller_id=promo.seller_id)
        return promo

    def list_promotions(self, seller_id: str, now: datetime | None = None) -> list[dict]:
        now = now or utcnow()
        return [
            {**self._promo_dict(p), "status": p.status(now)}
            for p in self.promotions.values()
            if p.seller_id == seller_id
        ]

    @staticmethod
    def _promo_dict(p: Promotion) -> dict:
        return {
            "id": p.id,
            "seller_id": p.seller_id,
            "name": p.name,
            "kind": p.kind.value,
            "discount_pct": str(p.discount_pct),
            "code": p.code,
            "starts_at": p.starts_at.isoformat(),
            "ends_at": p.ends_at.isoformat(),
            "min_order_total": str(p.min_order_total),
            "max_uses": p.max_uses,
            "uses": p.uses,
            "applies_to": p.applies_to,
            "audience": p.audience,
        }

    def redeem(
        self,
        seller_id: str,
        order_total: Decimal,
        now: datetime | None = None,
        code: str | None = None,
        audience: str | None = None,
    ) -> OrderPricing:
        now = now or utcnow()
        seller_promos = [p for p in self.promotions.values() if p.seller_id == seller_id]
        result = apply_promotions(order_total, seller_promos, now, code=code, audience=audience)
        for applied in result.applied:
            promo = self.promotions[applied.promotion_id]
            promo.uses += 1
            self._log(
                "code_redeemed",
                promotion_id=promo.id,
                seller_id=seller_id,
                discount=str(applied.discount_amount),
            )
        return result

    # --- experiments ----------------------------------------------------
    def create_experiment(self, experiment: Experiment) -> Experiment:
        if experiment.id in self.experiments:
            raise ServiceError(f"experiment {experiment.id} already exists")
        if not 0 <= experiment.rollout_pct <= 100:
            raise ServiceError("rollout_pct must be between 0 and 100")
        self.experiments[experiment.id] = experiment
        self._log("experiment_created", experiment_id=experiment.id)
        return experiment

    def enroll(self, experiment_id: str, seller_id: str) -> str:
        exp = self.experiments.get(experiment_id)
        if exp is None:
            raise ServiceError(f"unknown experiment {experiment_id}")
        variant = assign_variant(seller_id, experiment_id, exp.rollout_pct)
        if variant != "not_enrolled":
            exp.record_exposure(variant)
            self._log("exposure", experiment_id=experiment_id, seller_id=seller_id, variant=variant)
        return variant

    def convert(self, experiment_id: str, seller_id: str) -> str:
        exp = self.experiments.get(experiment_id)
        if exp is None:
            raise ServiceError(f"unknown experiment {experiment_id}")
        variant = assign_variant(seller_id, experiment_id, exp.rollout_pct)
        if variant != "not_enrolled":
            exp.record_conversion(variant)
            self._log("conversion", experiment_id=experiment_id, seller_id=seller_id, variant=variant)
        return variant

    def experiment_report(self, experiment_id: str) -> dict:
        exp = self.experiments.get(experiment_id)
        if exp is None:
            raise ServiceError(f"unknown experiment {experiment_id}")
        return summarize_experiment(exp)
