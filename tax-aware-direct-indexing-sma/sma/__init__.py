"""Tax-aware direct-indexing SMA engine.

A separately managed account (SMA) that holds the individual stocks of a
benchmark index directly, instead of holding an index fund.  Holding the
stocks directly lets the account harvest tax losses lot by lot while
staying close to the benchmark, and lets a client exclude names for
values-alignment reasons.

All market data is synthetic and seeded in code.  No real security, price,
index, or client data appears anywhere, and nothing here was used in
production or by any real company.
"""
