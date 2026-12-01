"""End-to-end demo: generate 500 synthetic events, run the sensor
pipeline, print the run report. Expected: 2+ findings (the planted
unsigned-exec-outbound pattern and the file-access burst), 0 drops
with the default ring capacity, 0 telemetry loss.
"""

from linux_sensor.pipeline import run_pipeline


def main() -> None:
    report = run_pipeline(event_count=500, seed=7,
                          ring_capacity=256, workers=2)
    print(report.summary())


if __name__ == "__main__":
    main()
