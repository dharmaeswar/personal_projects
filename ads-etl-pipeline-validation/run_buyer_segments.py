from ads_etl.buyer_segments import build
if __name__=="__main__":
    r=build()
    print(f"Raw {r.raw} Fact {r.fact} Quarantined {r.quarantined} Late {r.late}")
    print(f"Fact spend ${r.fact_spend} Segment spend ${r.segment_spend} Reconciled {r.reconciled}")
    for s in r.segments: print(s)
