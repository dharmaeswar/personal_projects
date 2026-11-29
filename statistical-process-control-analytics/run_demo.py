"""Demo: seed synthetic wafer-thickness measurements, run SPC analysis.

Simulates a factory lot: 25 subgroups of 5 thickness readings each,
stored in SQLite, then analysed with X-bar/R charts, Western Electric
rules and capability indices. A deliberate upward shift in the last
subgroups shows the rules firing. All data is synthetic.
"""

import random

from spc import (add_lot, add_measurements, analyse, connect,
                 subgroups_for_lot, text_report)

LSL, USL = 740.0, 760.0  # specification limits, microns


def seed(conn, lot_id="WAFER-LOT-1042", seed_value=42):
    random.seed(seed_value)
    add_lot(conn, lot_id, "wafer thickness", "microns")
    for subgroup in range(25):
        # Process centred at 750 with sigma ~2; last 5 subgroups shift +4.
        centre = 750.0 + (4.0 if subgroup >= 20 else 0.0)
        values = [round(random.gauss(centre, 2.0), 2) for _ in range(5)]
        add_measurements(conn, lot_id, subgroup, values)
    return lot_id


def main():
    conn = connect()
    lot_id = seed(conn)
    subgroups = subgroups_for_lot(conn, lot_id)
    analysis = analyse(subgroups, LSL, USL)
    print(text_report(lot_id, "wafer thickness", "microns", analysis))


if __name__ == "__main__":
    main()
