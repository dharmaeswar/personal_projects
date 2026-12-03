# SPAN-Style Portfolio Margin Report

Synthetic cleared energy portfolio (WTI / Brent / NatGas futures and options).

## Initial margin

| Group | Scanning risk | Worst scenario | Short option minimum |
|---|---:|---:|---:|
| BRENT | $52,470.54 | 13 | $0.00 |
| NATGAS | $80,000.00 | 14 | $0.00 |
| WTI | $67,663.07 | 14 | $6,250.00 |

- Intercommodity spread credit: $22,507.47
- **Initial margin: $183,876.14**

## VaR and stress

- 1-day historical-simulation VaR (99%): $52,403.93
- 1-day historical-simulation VaR (95%): $36,603.58
- Margin covers 99% VaR: yes

| Stress scenario | Loss |
|---|---:|
| price -20%, vol +50% | $160,484.62 |
| price +20%, vol +50% | $0.00 |
| price -10%, vol +100% | $71,211.80 |
| price -30%, vol unchanged | $240,021.86 |

- Stress add-on (worst stress loss above margin): $56,145.72
- **Total margin with stress add-on: $240,021.86**

C++ engine and independent Python reference agree within 1e-6 relative on every group.
