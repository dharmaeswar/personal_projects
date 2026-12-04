"""CI entry point: lint the Terraform/Terragrunt HCL under `terraform/`.

Usage: python -m ops.iac_lint_check
Exits non-zero when any check fails. No Terraform binary is invoked and
no real AWS account is contacted.
"""

import os
import sys

from ops.iac_lint import lint_tree, summarize


def main():
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "terraform")
    checks = lint_tree(root)
    for check in checks:
        print(f"{check['status'].upper():4} {check['name']}: {check['detail']}")
    print(summarize(checks))
    return 0 if all(c["status"] == "pass" for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
