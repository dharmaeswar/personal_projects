"""CI entry point: IAM guardrail checks over demo policy data.

Usage: python -m ops.iam_guardrail_check
The policy below mirrors the CI deploy policy in
`terraform/modules/iam/main.tf` (read-only ECR pulls on "*", image
pushes scoped to one repository). Secrets and roles are synthetic demo
data. Exits non-zero when any check fails. No real AWS account is
contacted.
"""

import sys

from ops.iam_guardrails import (
    check_policy,
    check_role_last_used,
    check_secret_rotation,
    summarize,
)

# Mirror of the ci_deploy policy in terraform/modules/iam/main.tf.
CI_DEPLOY_POLICY = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ecr:GetAuthorizationToken",
                "ecr:BatchCheckLayerAvailability",
                "ecr:GetDownloadUrlForLayer",
                "ecr:BatchGetImage",
            ],
            "Resource": "*",
        },
        {
            "Effect": "Allow",
            "Action": [
                "ecr:PutImage",
                "ecr:InitiateLayerUpload",
                "ecr:UploadLayerPart",
                "ecr:CompleteLayerUpload",
            ],
            "Resource": "arn:aws:ecr:us-east-1:123456789012:repository/platform-ops",
        },
    ],
}

DEMO_SECRETS = [
    {"name": "db-password", "last_rotated": "2026-11-20"},
    {"name": "api-key", "last_rotated": "2026-12-01"},
]

DEMO_ROLES = [
    {"name": "platform-ops-prod-cluster", "last_used": "2026-12-04"},
    {"name": "platform-ops-prod-nodes", "last_used": "2026-12-04"},
]


def main():
    checks = []
    checks.extend(check_policy(CI_DEPLOY_POLICY))
    checks.extend(check_secret_rotation(DEMO_SECRETS, today="2026-12-04"))
    checks.extend(check_role_last_used(DEMO_ROLES, today="2026-12-04"))
    for check in checks:
        print(f"{check['status'].upper():4} {check['name']}: {check['detail']}")
    print(summarize(checks))
    return 0 if all(c["status"] == "pass" for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
