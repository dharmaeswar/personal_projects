"""AI-generated code verification: review generated code before it ships.

The JD's AI skills ask for exactly this: review the provenance, licensing,
correctness, maintainability, security, test adequacy, and architectural fit
of generated code. Nothing here calls a model — the checks are deterministic
rules over the change itself, so a human reviewer can trust the verdict.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LICENSE_ALLOWLIST = {"MIT", "Apache-2.0", "BSD-3-Clause", "proprietary"}
UNSAFE_CALLS = ("eval(", "exec(", "os.system(", "subprocess.call(")
SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|password|secret|token)\s*=\s*['\"][^'\"]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)
MAX_FUNCTION_LINES = 60
MAX_FILE_LINES = 500


@dataclass
class GeneratedChange:
    """One AI-assisted change, with the facts a reviewer needs."""

    change_id: str
    model: str
    prompt_hash: str
    license: str
    files: dict[str, str] = field(default_factory=dict)  # path -> source text
    tests_passed: bool = False
    test_coverage: float = 0.0
    target_layer: str = ""
    allowed_layers: list[str] = field(default_factory=list)

    def verify(self) -> list[str]:
        """Return every verification failure; empty means the change is clean."""
        findings: list[str] = []
        if not self.model.strip():
            findings.append("provenance missing: generating model is not recorded")
        if not self.prompt_hash.strip():
            findings.append("provenance missing: prompt hash is not recorded")
        if self.license not in LICENSE_ALLOWLIST:
            findings.append(f"license is not on the allowlist: {self.license}")
        if not self.tests_passed:
            findings.append("correctness not shown: tests did not pass")
        if self.test_coverage < 0.80:
            findings.append(
                f"test adequacy is below the 80% target: {self.test_coverage:.0%}"
            )
        for path, source in self.files.items():
            lines = source.splitlines()
            if len(lines) > MAX_FILE_LINES:
                findings.append(
                    f"maintainability: {path} has {len(lines)} lines (max {MAX_FILE_LINES})"
                )
            for call in UNSAFE_CALLS:
                if call in source:
                    findings.append(f"security: unsafe call {call} in {path}")
            for pattern in SECRET_PATTERNS:
                if pattern.search(source):
                    findings.append(
                        f"security: possible hard-coded secret in {path}"
                    )
        if self.target_layer and self.target_layer not in self.allowed_layers:
            findings.append(
                f"architectural fit: {self.target_layer} is not an allowed layer"
            )
        return findings

    def is_clean(self) -> bool:
        return not self.verify()
