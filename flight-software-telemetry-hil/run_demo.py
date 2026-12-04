"""End-to-end demo: scripted flight, ground report, HIL bench, release gate."""

from flight_telemetry.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["demo", "--ticks", "300"]))
