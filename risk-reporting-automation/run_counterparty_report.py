"""Write reports/counterparty_exposure.txt and .csv (synthetic data)."""
import csv
from pathlib import Path
from risk_reporting.counterparty import csv_rows, daily_report, generate
ROOT=Path(__file__).resolve().parent
if __name__=="__main__":
    cps,trades=generate(); out=ROOT/"reports"; out.mkdir(exist_ok=True)
    (out/"counterparty_exposure.txt").write_text(daily_report(cps,trades))
    with open(out/"counterparty_exposure.csv","w",newline="") as f:
        csv.writer(f).writerows(csv_rows(cps,trades))
    print(daily_report(cps,trades))
