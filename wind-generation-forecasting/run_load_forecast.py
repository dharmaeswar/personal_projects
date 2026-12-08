"""Demo: generate synthetic load data, train, backtest, and report.

Prints pooled MAE / RMSE / bias / skill vs persistence for a
gradient-boosting electricity load forecaster, using the same model
family and expanding-window backtest as the wind forecaster.
"""

from __future__ import annotations

from wind_forecast.backtest import backtest
from wind_forecast.load import (
    LOAD_FEATURE_COLUMNS,
    PEAK_MW,
    add_load_features,
    generate_load_data,
)


def main() -> None:
    raw = generate_load_data(days=180, seed=123)
    print(f"Generated {len(raw)} hourly rows, "
          f"mean load {raw['load_mw'].mean():.1f} MW, "
          f"peak {raw['load_mw'].max():.1f} MW")

    feats = add_load_features(raw)
    target = feats["load_mw"]
    result = backtest(feats, target, LOAD_FEATURE_COLUMNS, clip_hi=PEAK_MW)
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
