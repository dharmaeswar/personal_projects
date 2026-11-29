from tradeops.ingest import parse_trades_csv, to_csv

HEADER = ("trade_id,symbol,side,quantity,price,trade_date,venue,"
          "counterparty,currency,asset_class\n")
GOOD = HEADER + ("T1,AAPL,BUY,100,150.00,2026-11-23,NYSE,CP-1,USD,Equities\n"
                 "T2,MSFT,SELL,200,300.50,2026-11-24,NASDAQ,CP-2,USD,Equities\n")


def test_parses_valid_rows():
    result = parse_trades_csv(GOOD)
    assert result.accepted_count == 2
    assert result.rejected == [] and result.duplicates == []
    assert result.accepted[0].trade_id == "T1"
    assert result.accepted[1].side == "SELL"


def test_duplicate_trade_id_kept_once():
    text = GOOD + "T1,AAPL,BUY,100,150.00,2026-11-23,NYSE,CP-1,USD,Equities\n"
    result = parse_trades_csv(text)
    assert result.accepted_count == 2
    assert result.duplicates == ["T1"]


def test_invalid_rows_rejected_not_fatal():
    text = HEADER + (
        "T1,AAPL,BUY,0,150.00,2026-11-23,NYSE,CP-1,USD,Equities\n"
        "T2,AAPL,HOLD,100,150.00,2026-11-23,NYSE,CP-1,USD,Equities\n"
        "T3,AAPL,BUY,100,not-a-price,2026-11-23,NYSE,CP-1,USD,Equities\n"
        "T4,AAPL,BUY,100,150.00,23-Nov-2026,NYSE,CP-1,USD,Equities\n"
        "T5,MSFT,SELL,50,300.00,2026-11-24,NASDAQ,CP-2,USD,Equities\n")
    result = parse_trades_csv(text)
    assert result.accepted_count == 1
    assert result.accepted[0].trade_id == "T5"
    assert len(result.rejected) == 4


def test_csv_round_trip():
    result = parse_trades_csv(GOOD)
    again = parse_trades_csv(to_csv(result.accepted))
    assert again.accepted_count == 2
    assert again.accepted[0] == result.accepted[0]
