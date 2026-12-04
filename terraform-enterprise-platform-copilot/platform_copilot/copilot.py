"""GenAI-powered developer copilot (deterministic stand-in).

A real deployment would call an LLM (LangChain / OpenAI Agents style) with
retrieval over the module catalog. Here the copilot is a transparent,
rule-based stand-in so every run is reproducible offline: it matches a
natural-language request against the module catalog (retrieval), drafts a
Terraform module call, explains a plan in plain words, and suggests a fix
for each policy violation. No network or model call is made.
"""

from __future__ import annotations

import re

from .modules import MODULES

# Keywords that map a request to a module (the retrieval step).
_KEYWORDS = {
    "vpc": ("vpc", "network", "subnet", "private network"),
    "s3-private-bucket": ("s3", "bucket", "object storage", "store files"),
    "eks-cluster": ("eks", "kubernetes", "k8s", "cluster", "container"),
    "rds-postgres": ("rds", "postgres", "database", "sql database", "relational"),
    "lambda-service": ("lambda", "serverless", "function", "api endpoint"),
    "azure-vnet": ("azure", "vnet", "virtual network", "resource group"),
    "datadog-monitor": ("datadog", "monitor", "alert", "dashboard", "observability"),
}


def retrieve_module(request):
    """Return the best-matching module name for a request, or None."""
    text = request.lower()
    best, best_score = None, 0
    for name, keywords in _KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in text)
        if score > best_score:
            best, best_score = name, score
    return best


def draft_module_call(request, tags=None):
    """Draft a Terraform module call from a natural-language request.

    Returns {"module": ..., "hcl": ..., "explanation": ...} or
    {"module": None, "hcl": None, "explanation": ...} when nothing matches.
    """
    name = retrieve_module(request)
    if name is None:
        return {
            "module": None,
            "hcl": None,
            "explanation": (
                "I could not match that request to a module in the registry. "
                "Try naming a service, for example a VPC, an S3 bucket, "
                "an EKS cluster, an RDS database, a Lambda function, "
                "an Azure virtual network, or a Datadog monitor."
            ),
        }
    module = MODULES[name]
    lines = [f'module "{name}" {{', f'  source  = "./modules/{name}"', f'  version = "{module["version"]}"']
    for key, value in module["inputs"].items():
        rendered = f'"{value}"' if isinstance(value, str) else str(value).lower()
        lines.append(f"  {key} = {rendered}")
    for tag, value in (tags or {}).items():
        lines.append(f"  # tag {tag} = {value}")
    lines.append("}")
    return {
        "module": name,
        "hcl": "\n".join(lines),
        "explanation": (
            f"Drafted a call to the {name} module (v{module['version']}): "
            f"{module['description']} Defaults are the enterprise-safe values; "
            "adjust the inputs and run the Sentinel policies before applying."
        ),
    }


def explain_plan(plan):
    """Explain a rendered plan in plain words."""
    services = ", ".join(plan.get("services") or plan.get("aws_services", []))
    return (
        f"This plan provisions the {plan['module']} module (v{plan['version']}) "
        f"on {plan.get('cloud', 'aws')} in {plan['region']}, using {services}. "
        f"Estimated cost is ${plan['estimated_monthly_usd']} per month. "
        f"Tags: {', '.join(f'{k}={v}' for k, v in sorted(plan['tags'].items()))}."
    )


# Fix suggestions keyed by policy name.
_FIXES = {
    "required-tags": "Add the missing tags to the module call: owner, cost-center and environment are required.",
    "allowed-region": "Change the region to one of us-east-1, us-east-2, us-west-2, eastus or centralus.",
    "no-public-access": "Set block_public_access to true on the S3 bucket.",
    "encryption-at-rest": "Turn encryption back on for the storage input.",
    "cost-cap": "Pick a smaller instance size or fewer nodes to bring the monthly cost under the cap.",
    "backup-retention": "Raise backup_retention_days to 7 or more.",
    "monitor-notification": "Set notify_channel on the Datadog monitor so the alert pages someone.",
}


def suggest_fixes(evaluation):
    """Return one fix suggestion per violation in an evaluation result."""
    return [
        {"policy": v["policy"], "violation": v["message"], "fix": _FIXES.get(v["policy"], "Review the policy and adjust the plan.")}
        for v in evaluation["violations"]
    ]


def summarize_text(text, max_words=25):
    """Short extractive summary used by the copilot for long plan output."""
    words = re.findall(r"\S+", text)
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]) + " ..."
