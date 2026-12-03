# SBL Collateral LTV Report (synthetic demo portfolio)

Loan: $6,000,000.00
Market value: $11,300,000.00
Lending value (after haircuts): $8,835,000.00
Portfolio LTV: 67.91%
Max loan at 70% ceiling: $6,184,500.00
Headroom to ceiling: $184,500.00
Margin call at 75% maintenance: $0.00

## Positions
- US large-cap equities (Equities): MV $4,000,000.00, lending $3,000,000.00
- IG corporate bonds (Fixed Income): MV $3,000,000.00, lending $2,700,000.00
- Autocallable structured notes (Structured Notes): MV $1,500,000.00, lending $975,000.00
- Diversified mutual funds (Funds): MV $2,000,000.00, lending $1,600,000.00
- Gold and energy commodities (Commodities): MV $800,000.00, lending $560,000.00

## Stress scenarios
- Equities -20%: LTV 72.86%, margin call $0.00
- Commodities -30%: LTV 69.23%, margin call $0.00
- Rates +100bp (FI -8%): LTV 69.61%, margin call $0.00
- Structured notes -25%: LTV 69.84%, margin call $0.00
- Broad sell-off: LTV 81.44%, margin call $474,562.50

Worst stress scenario: Broad sell-off
Derivatives initial margin (SPAN engine): $183,876.14
Total margin requirement (worst stress): $658,438.64
