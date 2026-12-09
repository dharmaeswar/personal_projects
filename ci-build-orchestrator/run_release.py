"""Demo: run a Terminal-style release train for an Android SDK.

A good train rolls out 2.14.0 to 100%; a bad one halts at the flaky-test
gate and rolls back to 2.13.0. Release velocity is printed from the
history of both runs.
"""

from ci_orchestrator.release import (
    Release,
    ReleaseTrain,
    release_velocity,
)


def main():
    good = ReleaseTrain(
        Release("terminal-android-sdk", "sdk", "2.14.0", "2.13.0"),
        flaky_budget=1,
    )
    print("Good train: terminal-android-sdk 2.14.0")
    for _ in range(4):
        result = good.advance(build_green=True, flaky_count=1,
                              open_incidents=0)
        print(f"  -> {result['status']} at {result['stage']}%")
    print(f"  fully rolled out: {good.fully_rolled_out}")

    bad = ReleaseTrain(
        Release("terminal-android-sdk", "sdk", "2.15.0", "2.14.0"),
        flaky_budget=1,
    )
    print("Bad train: terminal-android-sdk 2.15.0")
    bad.advance(build_green=True, flaky_count=1, open_incidents=0)
    result = bad.advance(build_green=True, flaky_count=4,
                         open_incidents=0)
    print(f"  -> {result['status']} at {result['stage']}%: "
          f"{'; '.join(result['reasons'])}")
    print(f"  rolled back to: {bad.rollback()}")

    history = [
        {"version": "2.12.0", "ready_day": 0, "full_rollout_day": 3},
        {"version": "2.13.0", "ready_day": 7, "full_rollout_day": 9},
        {"version": "2.14.0", "ready_day": 14, "full_rollout_day": 18},
    ]
    print("Release velocity:", release_velocity(history))


if __name__ == "__main__":
    main()
