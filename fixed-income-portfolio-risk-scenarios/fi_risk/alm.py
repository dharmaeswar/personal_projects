"""Synthetic ALM balance-sheet / NII forecast with FTP and rate scenarios."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Position:
    line: str; balance: float; rate: float; beta: float; asset: bool

BOOK=[Position("Loans",800e6,.055,.35,True),Position("Securities",250e6,.038,.10,True),
Position("Deposits",900e6,.021,.45,False),Position("Borrowings",120e6,.046,.80,False)]

def forecast(shock_bp=0, ftp_bp=180, book=BOOK):
    shock=shock_bp/10000; rows=[]
    for p in book:
        r=max(p.rate+p.beta*shock,0); interest=p.balance*r
        ftp=p.balance*ftp_bp/10000
        contribution=(interest-ftp) if p.asset else (ftp-interest)
        rows.append({"line":p.line,"balance":p.balance,"rate":r,"interest":interest,"ftp_contribution":contribution})
    nii=sum(r["interest"] if p.asset else -r["interest"] for r,p in zip(rows,book))
    return {"shock_bp":shock_bp,"nii":nii,"rows":rows,"ftp_total":sum(r["ftp_contribution"] for r in rows)}

def scenario_table(shocks=(-100,-50,0,50,100,200)):
    base=forecast(0)["nii"]
    return [{"shock_bp":s,"nii":forecast(s)["nii"],"change":forecast(s)["nii"]-base} for s in shocks]

def validate():
    f=forecast(0); assert abs(f["nii"]-sum((r["interest"] if p.asset else -r["interest"]) for r,p in zip(f["rows"],BOOK)))<1e-6
    assert forecast(100)["nii"]!=f["nii"]
    return True
