// CI/CD integration for the AI Developer Review Toolkit.
//
// The JD skill this implements is "integrate AI capabilities into CI/CD
// pipelines, testing, code review, and developer feedback loops". A CI job
// calls `ciGate` with the parsed diff and gets one verdict, one exit code
// and one JSON payload to post back to the review system. Deterministic
// only: the gate runs the static rules, the generated-code verification
// and the prompt evaluation, then stops. No network call happens here.
import type { ParsedDiff } from "./diff.ts";
import { reviewChange } from "./review.ts";
import type { ReviewResult } from "./review.ts";
import { verifyGeneratedCode } from "./verification.ts";
import type { VerificationInput, VerificationResult } from "./verification.ts";
import { evaluatePrompt } from "./context.ts";
import type { EvalCase, EvalResult } from "./context.ts";

export type GateVerdict = "PASS" | "NEEDS_REVIEW" | "BLOCK";

export interface CiGateOptions {
  verification?: VerificationInput;
  /** Prompt-eval cases plus the candidate function under test, when the job evaluates prompts. */
  promptEval?: { cases: EvalCase[]; candidate: (input: string) => string };
}

export interface CiGateResult {
  verdict: GateVerdict;
  /** Exit code for the CI step: 0 pass, 1 needs review, 2 block. */
  exitCode: number;
  review: ReviewResult;
  verification?: VerificationResult;
  promptEval?: EvalResult;
  summary: string;
}

function verdictFrom(review: ReviewResult, verification?: VerificationResult, promptEval?: EvalResult): GateVerdict {
  if (review.verdict === "BLOCK") return "BLOCK";
  if (verification !== undefined && verification.verdict === "BLOCK") return "BLOCK";
  if (promptEval !== undefined && promptEval.passRate < 1) return "NEEDS_REVIEW";
  if (review.verdict === "NEEDS_REVIEW") return "NEEDS_REVIEW";
  if (verification !== undefined && verification.verdict === "NEEDS_REVIEW") return "NEEDS_REVIEW";
  return "PASS";
}

/** Run the full gate for one change: review, generated-code verification, prompt evaluation. */
export function ciGate(diff: ParsedDiff, opts: CiGateOptions = {}): CiGateResult {
  const review = reviewChange(diff);
  const verification =
    opts.verification !== undefined ? verifyGeneratedCode(diff, opts.verification) : undefined;
  const promptEval =
    opts.promptEval !== undefined
      ? evaluatePrompt(opts.promptEval.cases, opts.promptEval.candidate)
      : undefined;
  const verdict = verdictFrom(review, verification, promptEval);
  const exitCode = verdict === "PASS" ? 0 : verdict === "NEEDS_REVIEW" ? 1 : 2;
  const parts = [`review ${review.verdict} (${review.findings.length} findings)`];
  if (verification !== undefined) parts.push(`verification ${verification.verdict}`);
  if (promptEval !== undefined) {
    parts.push(`prompt eval ${promptEval.passed}/${promptEval.passed + promptEval.failed} passed`);
  }
  return { verdict, exitCode, review, verification, promptEval, summary: parts.join("; ") };
}

/** The JSON payload a CI job posts back to the review system. No network call here — the caller sends it. */
export function reviewHookPayload(gate: CiGateResult, changeRef: string): Record<string, unknown> {
  return {
    change: changeRef,
    verdict: gate.verdict,
    exitCode: gate.exitCode,
    summary: gate.summary,
    findings: gate.review.findings.map((f) => ({
      rule: f.ruleId,
      severity: f.severity,
      file: f.file,
      line: f.lineNo,
      message: f.message,
    })),
    verification:
      gate.verification === undefined
        ? undefined
        : {
            verdict: gate.verification.verdict,
            checks: gate.verification.checks.map((c) => ({ label: c.label, status: c.status })),
          },
    promptEval:
      gate.promptEval === undefined
        ? undefined
        : { passed: gate.promptEval.passed, failed: gate.promptEval.failed, passRate: gate.promptEval.passRate },
  };
}
