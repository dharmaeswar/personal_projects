"""Small CLI: fleet summary, hardening score, workload checks, demo.

Usage:
    python3 -m rhel_ops.cli fleet
    python3 -m rhel_ops.cli harden
    python3 -m rhel_ops.cli demo
"""

import argparse
import sys

from run_demo import build_fleet, good_config, good_workload
from rhel_ops.hardening import hardening_score
from rhel_ops.aws_workloads import run_workload_checks


def cmd_fleet(_args):
    fleet = build_fleet()
    print(f"servers: {fleet.count()}")
    for env in ("prod", "staging", "dev"):
        print(f"  {env}: {len(fleet.list_by_env(env))}")
    print(f"active: {len(fleet.active_servers())}")
    return 0


def cmd_harden(_args):
    print(f"hardening score (good config): "
          f"{hardening_score(good_config())}")
    return 0


def cmd_workload(_args):
    findings = run_workload_checks(good_workload())
    bad = [f for f in findings if not f.passed]
    for finding in findings:
        mark = "PASS" if finding.passed else "FAIL"
        print(f"[{mark}] {finding.check}: {finding.detail}")
    print(f"{len(findings) - len(bad)}/{len(findings)} passed")
    return 0 if not bad else 1


def cmd_demo(_args):
    import run_demo
    run_demo.main()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rhel_ops.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fleet")
    sub.add_parser("harden")
    sub.add_parser("workload")
    sub.add_parser("demo")
    args = parser.parse_args(argv)
    return {"fleet": cmd_fleet, "harden": cmd_harden,
            "workload": cmd_workload, "demo": cmd_demo}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
