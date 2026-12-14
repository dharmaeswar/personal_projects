"""Buyer-cloud audience segment warehouse (synthetic, stdlib only).

Models a buyer-side data platform job: stream-style ad events land in a
raw table, are deduplicated and validated into a modeled fact table
partitioned by event date, and roll up into audience-segment aggregates
with SQL. Bad rows are quarantined with reasons; late events are kept
and flagged; segment totals reconcile back to the fact table.

No real advertiser data, no broker, no warehouse service is called.
SQLite stands in for the warehouse so the SQL modeling is real.
"""
from __future__ import annotations
import sqlite3
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE raw_events(event_id TEXT, campaign_id TEXT, segment_id TEXT,
  event_date TEXT, impressions INTEGER, clicks INTEGER, spend_usd REAL);
CREATE TABLE fact_events(event_id TEXT PRIMARY KEY, campaign_id TEXT,
  segment_id TEXT, event_date TEXT, impressions INTEGER, clicks INTEGER,
  spend_usd REAL, late_arriving INTEGER);
CREATE TABLE quarantine(event_id TEXT, reason TEXT);
CREATE TABLE dim_segment(segment_id TEXT PRIMARY KEY, segment_name TEXT);
"""

@dataclass
class SegmentReport:
    raw: int; fact: int; quarantined: int; late: int
    fact_spend: float; segment_spend: float; reconciled: bool
    segments: list

def seed_events():
    rows=[]; 
    for i in range(120):
        rows.append((f"ev{i}", f"cmp{i%6}", f"seg{i%4}",
                     f"2026-12-{1+i%10:02d}", 100+i, i%20, round((i%20)*1.5,2)))
    rows.append(rows[0])  # duplicate event_id
    rows.append(("bad1","cmp0","seg0","2026-12-05",10,99,5.0))   # clicks>impr
    rows.append(("bad2","cmp0",None,"2026-12-05",10,1,1.5))      # null segment
    rows.append(("late1","cmp1","seg1","2026-11-20",50,5,7.5))   # late
    return rows

def build(events=None, watermark="2026-12-01"):
    events = seed_events() if events is None else events
    con=sqlite3.connect(":memory:"); con.executescript(SCHEMA)
    con.executemany("INSERT INTO dim_segment VALUES (?,?)",
                    [(f"seg{i}", f"Segment {i}") for i in range(4)])
    con.executemany("INSERT INTO raw_events VALUES (?,?,?,?,?,?,?)", events)
    seen=set()
    for r in events:
        eid,cmp_,seg,dt,impr,clk,spend=r
        reason=None
        if eid in seen: reason="duplicate event_id"
        elif not seg: reason="null segment_id"
        elif clk>impr: reason="clicks exceed impressions"
        elif spend<0: reason="negative spend"
        seen.add(eid)
        if reason:
            con.execute("INSERT INTO quarantine VALUES (?,?)",(eid,reason)); continue
        con.execute("INSERT INTO fact_events VALUES (?,?,?,?,?,?,?,?)",
                    (eid,cmp_,seg,dt,impr,clk,spend,1 if dt<watermark else 0))
    segments=con.execute("""
      SELECT f.segment_id, d.segment_name, COUNT(*), SUM(f.impressions),
             SUM(f.clicks), ROUND(SUM(f.spend_usd),2)
      FROM fact_events f JOIN dim_segment d ON d.segment_id=f.segment_id
      GROUP BY f.segment_id ORDER BY f.segment_id""").fetchall()
    fact=con.execute("SELECT COUNT(*),COALESCE(SUM(spend_usd),0),SUM(late_arriving) FROM fact_events").fetchone()
    quar=con.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
    seg_spend=round(sum(s[5] for s in segments),2)
    return SegmentReport(len(events),fact[0],quar,fact[2] or 0,round(fact[1],2),
                         seg_spend, abs(seg_spend-round(fact[1],2))<0.01, segments)

if __name__=="__main__":
    r=build(); print(r)
