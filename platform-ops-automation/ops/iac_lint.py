"""Structural linter for the Terraform/Terragrunt HCL in `terraform/`.

Added Dec 4, 2026, for a Merciv Senior DevOps Engineer, Platform
Infrastructure application: Merciv's posting asks for Terraform /
Terragrunt IaC on AWS, EKS, and compliance-ready infrastructure. This
module checks the HCL files in this repo the way a CI lint step would —
without invoking the Terraform binary and without contacting any real
AWS account. All inputs are local files; nothing here describes a real
production environment.
"""

from __future__ import annotations

import os
import re

# Patterns that look like a hard-coded credential in HCL.
_SECRET_PATTERNS = (
    re.compile(r'(?i)\bpassword\s*=\s*"[^"$][^"]*"'),
    re.compile(r'(?i)\bsecret\s*=\s*"[^"$][^"]*"'),
    re.compile(r'aws_secret_access_key\s*=\s*"[^"$][^"]*"'),
    re.compile(r'(?i)token\s*=\s*"[^"$][^"]{8,}"'),
)

_REQUIRED_TAGS = ("Environment", "Owner", "CostCenter")


def _check(name, passed, detail):
    return {"name": name, "status": "pass" if passed else "fail", "detail": detail}


def lint_text(text, filename):
    """Lint one HCL file's text. Returns a list of check dicts."""
    checks = []
    checks.append(
        _check(
            f"{filename}:balanced-braces",
            text.count("{") == text.count("}"),
            "braces balanced"
            if text.count("{") == text.count("}")
            else f"unbalanced braces: {text.count('{')} open, {text.count('}')} close",
        )
    )
    checks.append(
        _check(
            f"{filename}:balanced-brackets",
            text.count("[") == text.count("]") and text.count("(") == text.count(")"),
            "brackets and parens balanced"
            if text.count("[") == text.count("]") and text.count("(") == text.count(")")
            else "unbalanced brackets or parens",
        )
    )
    checks.append(
        _check(
            f"{filename}:no-tabs",
            "\t" not in text,
            "no tab indentation" if "\t" not in text else "tab indentation found",
        )
    )
    secrets = [p.pattern for p in _SECRET_PATTERNS if p.search(text)]
    checks.append(
        _check(
            f"{filename}:no-hardcoded-secrets",
            not secrets,
            "no hard-coded credentials"
            if not secrets
            else f"possible hard-coded secret matching: {secrets[0]}",
        )
    )
    unlabeled = re.findall(r"(?m)^\s*(?:resource|module|data)\s*\{", text)
    checks.append(
        _check(
            f"{filename}:blocks-labeled",
            not unlabeled,
            "every resource/module/data block has a label"
            if not unlabeled
            else f"{len(unlabeled)} unlabeled block(s)",
        )
    )
    return checks


def lint_module_file(text, filename):
    """Extra checks for a Terraform module file (main.tf)."""
    checks = lint_text(text, filename)
    checks.append(
        _check(
            f"{filename}:required-version",
            'required_version' in text,
            "terraform required_version pinned"
            if 'required_version' in text
            else "no terraform required_version block",
        )
    )
    missing_tags = [t for t in _REQUIRED_TAGS if t not in text]
    checks.append(
        _check(
            f"{filename}:required-tags",
            not missing_tags,
            "Environment/Owner/CostCenter tags present"
            if not missing_tags
            else f"missing required tags: {', '.join(missing_tags)}",
        )
    )
    return checks


def lint_terragrunt_file(text, filename):
    """Extra checks for a terragrunt.hcl file."""
    checks = lint_text(text, filename)
    checks.append(
        _check(
            f"{filename}:has-inputs-or-remote-state",
            ("inputs" in text) or ("remote_state" in text),
            "has inputs or a remote_state block"
            if ("inputs" in text) or ("remote_state" in text)
            else "no inputs and no remote_state block",
        )
    )
    return checks


def lint_tree(root):
    """Lint every .tf and .hcl file under `root`. Returns a flat check list."""
    checks = []
    found = False
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in sorted(filenames):
            if not (name.endswith(".tf") or name.endswith(".hcl")):
                continue
            found = True
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            if name.endswith(".hcl"):
                checks.extend(lint_terragrunt_file(text, rel))
            else:
                checks.extend(lint_module_file(text, rel))
    if not found:
        checks.append(_check("terraform-tree:files-present", False, "no .tf or .hcl files found"))
    return checks


def summarize(checks):
    """One-line summary: how many checks passed out of the total."""
    passed = sum(1 for c in checks if c["status"] == "pass")
    return f"{passed}/{len(checks)} IaC lint checks passed"
