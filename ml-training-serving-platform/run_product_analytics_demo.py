"""Runner: AI/ML platform workflow-friction and release-impact report."""
from ml_platform.product_analytics import (backlog_priorities, friction_by_stage,
    generate_runs, release_impact)

if __name__ == "__main__":
    runs = generate_runs()
    print("Baseline friction by stage:")
    for row in friction_by_stage(runs):
        print(f"  {row['stage']:<20} median {row['median_minutes']:>6} min  failure {row['failure_rate']:.0%}")
    print("Release impact:", release_impact(runs))
    print("Backlog priorities:", backlog_priorities(friction_by_stage(runs), {"training": 5, "data_access": 2})[:3])
