// AI-generated code verification for the AI Developer Review Toolkit.
//
// The JD skill this implements is "AI-Generated Code Verification": review
// provenance, licensing, correctness, maintainability, security, test
// adequacy, and architectural fit of generated code. Every check is
// deterministic and cites the evidence it used, so a human reviewer can
// re-check it without trusting the model that wrote the code.
//
// No model call, no network. Provenance and license declarations are inputs
// supplied by the caller (e.g. from the coding assistant's own metadata);
// everything else is computed from the parsed diff.
import type { ParsedDiff } from "./diff.ts";
import { BUILTIN_RULES, scanFile, type Finding } from "./rules.ts";

export type Provenance = "github-copilot" | "azure-ai" | "human" | "unknown";
export type VerificationVerdict = "PASS" | "NEEDS_REVIEW" | "BLOCK";
export type CheckStatus = "pass" | "warn" | "fail";

export interface VerificationCheck {
  id: string;
  label: string;
  status: CheckStatus;
  detail: string;
}

export interface VerificationInput {
  /** Where the generated code came from. "unknown" means nobody declared it. */
  provenance: Provenance;
  /** Licenses declared for any third-party snippets the generation reused. */
  declaredLicenses?: string[];
  /** Paths the change is allowed to touch (layers the architecture owns). */
  allowedLayers?: string[];
}

export interface VerificationResult {
  verdict: VerificationVerdict;
  checks: VerificationCheck[];
  findings: Finding[];
}

// Licenses a team can accept in generated code without legal review.
const ALLOWED_LICENSES = new Set(["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "CC0-1.0"]);
const SECURITY_RULES = new Set(["hardcoded-secret", "dynamic-eval", "string-built-sql"]);
const DEFAULT_LAYERS = ["src/", "tests/", "examples/"];

function check(
  id: string,
  label: string,
  status: CheckStatus,
  detail: string,
): VerificationCheck {
  return { id, label, status, detail };
}

/** Verify AI-generated code in a parsed diff against the seven JD checks. */
export function verifyGeneratedCode(diff: ParsedDiff, input: VerificationInput): VerificationResult {
  const findings = diff.files.flatMap((f) => scanFile(f, BUILTIN_RULES));
  const checks: VerificationCheck[] = [];

  // 1. Provenance — generated code must say which assistant produced it.
  checks.push(
    input.provenance === "unknown"
      ? check("provenance", "Provenance", "fail", "No source declared for the generated code; record Copilot, Azure AI, or human authorship")
      : check("provenance", "Provenance", "pass", `Generated code declared as ${input.provenance}`),
  );

  // 2. Licensing — every declared third-party license must be on the allowlist.
  const declared = input.declaredLicenses ?? [];
  const unlisted = declared.filter((l) => !ALLOWED_LICENSES.has(l));
  checks.push(
    declared.length === 0
      ? check("licensing", "Licensing", "pass", "No third-party snippets declared")
      : unlisted.length === 0
        ? check("licensing", "Licensing", "pass", `Declared licenses all allowed: ${declared.join(", ")}`)
        : check("licensing", "Licensing", "fail", `License(s) need legal review: ${unlisted.join(", ")}`),
  );

  // 3. Correctness — a blocking deterministic finding means the code is not yet correct.
  const blocks = findings.filter((f) => f.severity === "block");
  checks.push(
    blocks.length === 0
      ? check("correctness", "Correctness", "pass", "No blocking deterministic findings")
      : check("correctness", "Correctness", "fail", `${blocks.length} blocking finding(s): ${[...new Set(blocks.map((b) => b.ruleId))].join(", ")}`),
  );

  // 4. Maintainability — over-long added lines are the measurable signal here.
  const longLines = findings.filter((f) => f.ruleId === "long-line");
  checks.push(
    longLines.length === 0
      ? check("maintainability", "Maintainability", "pass", "No added line over 120 characters")
      : longLines.length <= 3
        ? check("maintainability", "Maintainability", "warn", `${longLines.length} added line(s) over 120 characters`)
        : check("maintainability", "Maintainability", "fail", `${longLines.length} added lines over 120 characters; split them before merging`),
  );

  // 5. Security — the security subset of the blocking rules, named on its own.
  const security = blocks.filter((f) => SECURITY_RULES.has(f.ruleId));
  checks.push(
    security.length === 0
      ? check("security", "Security", "pass", "No security findings (secrets, eval/exec, string-built SQL)")
      : check("security", "Security", "fail", `${security.length} security finding(s): ${[...new Set(security.map((s) => s.ruleId))].join(", ")}`),
  );

  // 6. Test adequacy — every changed source file needs a test file in the change.
  const sourceFiles = diff.files.filter((f) => !f.isTestFile);
  const testFiles = diff.files.filter((f) => f.isTestFile);
  checks.push(
    sourceFiles.length === 0
      ? check("test-adequacy", "Test adequacy", "pass", "No source files changed")
      : testFiles.length > 0
        ? check("test-adequacy", "Test adequacy", "pass", `${testFiles.length} test file(s) in the change for ${sourceFiles.length} source file(s)`)
        : check("test-adequacy", "Test adequacy", "fail", "Source files changed with no test file in the change"),
  );

  // 7. Architectural fit — changed files must stay inside the allowed layers.
  const layers = input.allowedLayers ?? DEFAULT_LAYERS;
  const outside = diff.files.filter((f) => !layers.some((l) => f.path.startsWith(l)));
  checks.push(
    outside.length === 0
      ? check("architectural-fit", "Architectural fit", "pass", `All changed files inside allowed layers: ${layers.join(", ")}`)
      : check("architectural-fit", "Architectural fit", "warn", `File(s) outside allowed layers: ${outside.map((f) => f.path).join(", ")}`),
  );

  const fails = checks.filter((c) => c.status === "fail");
  const warns = checks.filter((c) => c.status === "warn");
  const hardFail = fails.some((c) => c.id === "correctness" || c.id === "security");
  const verdict: VerificationVerdict =
    hardFail ? "BLOCK" : fails.length > 0 || warns.length > 0 ? "NEEDS_REVIEW" : "PASS";

  return { verdict, checks, findings };
}
