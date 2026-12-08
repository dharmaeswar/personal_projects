"""Demo: generate synthetic wind-farm data, train, backtest, and report.

Prints pooled MAE / RMSE / bias / skill vs persistence for a
gradient-boosting wind generation forecaster, plus the provider-blend
improvement over the raw NWP feeds.
"""

from __future__ import annotations

import numpy as np

from wind_forecast.backtest import backtest
from wind_forecast.blending import blend_providers
from wind_forecast.data import generate_wind_farm_data
from wind_forecast.data_quality import quality_report
from wind_forecast.features import FEATURE_COLUMNS, add_features
from wind_forecast.metrics import mae


def main() -> None:
    raw = generate_wind_farm_data(days=180, seed=42)
    print(quality_report(raw))
    print(f"Generated {len(raw)} hourly rows, "
          f"{raw['generation_mw'].isna().sum()} SCADA gaps")

    blended = blend_providers(raw["nwp_a_ms"], raw["nwp_b_ms"], raw["wind_speed_ms"])
    valid = raw["wind_speed_ms"].notna() & blended.notna()
    print(f"Blended NWP wind MAE: {mae(raw['wind_speed_ms'][valid], blended[valid]):.2f} m/s "
          f"(provider A: {mae(raw['wind_speed_ms'][valid], raw['nwp_a_ms'][valid]):.2f}, "
          f"provider B: {mae(raw['wind_speed_ms'][valid], raw['nwp_b_ms'][valid]):.2f})")

    feats = add_features(raw)
    target = feats["generation_mw"]
    result = backtest(feats, target, FEATURE_COLUMNS)
    for fold in result["folds"]:
        print(f"Fold from {fold['fold_start'][:10]}: "
              f"MAE {fold['mae_mw']:.2f} MW, RMSE {fold['rmse_mw']:.2f} MW, "
              f"bias {fold['bias_mw']:+.2f} MW, "
              f"skill {fold['skill_vs_persistence']:.3f}")
    pooled = result["pooled"]
    print(f"Pooled: MAE {pooled['mae_mw']:.2f} MW, "
          f"RMSE {pooled['rmse_mw']:.2f} MW, bias {pooled['bias_mw']:+.2f} MW, "
          f"skill vs persistence {pooled['skill_vs_persistence']:.3f}")


if __name__ == "__main__":
    main()
