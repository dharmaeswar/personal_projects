"""Demo: Karpenter-style node autoscaling on a synthetic fleet.

Builds a synthetic 3-node fleet, plans scale-out for pending pods
(provisioning a node when nothing fits), then plans consolidation of
under-used nodes. Prints both plans and a one-line summary.

Synthetic data only; no real cluster is contacted.
"""

import json

from ops.node_autoscaler import (
    generate_synthetic_fleet,
    plan_consolidation,
    plan_scale_out,
    summarize_plan,
)


def main():
    nodes, pools, pending = generate_synthetic_fleet()
    scale_out = plan_scale_out(pending, nodes, pools)
    consolidation = plan_consolidation(nodes)
    print("=== Scale-out plan ===")
    print(json.dumps(
        {k: v for k, v in scale_out.items() if k != "new_nodes"},
        indent=2,
    ))
    print("=== Consolidation plan ===")
    print(json.dumps(consolidation, indent=2))
    print("=== Summary ===")
    print(summarize_plan(scale_out, consolidation))


if __name__ == "__main__":
    main()
