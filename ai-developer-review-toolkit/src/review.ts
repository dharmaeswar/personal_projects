// Verdicts and risk scores for the AI Developer Review Toolkit.
// The score is transparent: every point comes from a named signal, so a
// team can see exactly why a change scored what it did.
import type { ParsedDiff } from "./diff.ts";
import { BUILTIN_RULES, scanFile, type Finding, type Rule } from "./rules.ts";

export type Verdict = "APPROVE" | "NEEDS_REVIEW" | "BLOCK";

export interface ReviewResult {
  verdict: Verdict;
  riskScore: number;
  findings: Finding[];
  reasons: string[];
  suggestedReviewers: string[];
  filesChanged: number;
  linesAdded: number;
  linesRemoved: number;
}

export interface ReviewOptions {
  rules?: Rule[];
  owners?: Record<string, string[]>;
  largeChangeLines?: number;
  largeChangeFiles?: number;
}

const SEVERITY_POINTS = { block: 40, warn: 10, info: 2 } as const;

function suggestReviewers(diff: ParsedDiff, owners: Record<string, string[]>): string[] {
  const out: string[] = [];
  for (const file of diff.files) {
    let best = "";
    for (const prefix of Object.keys(owners)) {
      if (file.path.startsWith(prefix) && prefix.length > best.length) best = prefix;
    }
    if (best) {
      for (const r of owners[best]) if (!out.includes(r)) out.push(r);
    }
  }
  return out;
}

export function reviewChange(diff: ParsedDiff, opts: ReviewOptions = {}): ReviewResult {
  const rules = opts.rules ?? BUILTIN_RULES;
  const findings = diff.files.flatMap((f) => scanFile(f, rules));
  const reasons: string[] = [];
  let score = 0;

  for (const f of findings) score += SEVERITY_POINTS[f.severity];

  const blocks = findings.filter((f) => f.severity === "block");
  if (blocks.length > 0) {
    reasons.push(`${blocks.length} blocking finding(s): ${[...new Set(blocks.map((b) => b.ruleId))].join(", ")}`);
  }

  const largeLines = opts.largeChangeLines ?? 400;
  const largeFiles = opts.largeChangeFiles ?? 10;
  const isLarge = diff.totalAdded >= largeLines || diff.files.length >= largeFiles;
  if (isLarge) {
    score += 15;
    reasons.push(`Large change: ${diff.totalAdded} lines added across ${diff.files.length} files`);
  }

  const sourceFiles = diff.files.filter((f) => !f.isTestFile);
  const testFiles = diff.files.filter((f) => f.isTestFile);
  const missingTests = sourceFiles.length > 0 && testFiles.length === 0;
  if (missingTests) {
    score += 10;
    reasons.push("Source files changed with no test file in the change");
  }

  const capped = Math.min(100, score);
  const verdict: Verdict =
    blocks.length > 0 ? "BLOCK" : capped >= 25 || isLarge || missingTests ? "NEEDS_REVIEW" : "APPROVE";
  if (verdict === "APPROVE") reasons.push("No blocking findings, small change, tests present or no source change");

  return {
    verdict,
    riskScore: capped,
    findings,
    reasons,
    suggestedReviewers: suggestReviewers(diff, opts.owners ?? {}),
    filesChanged: diff.files.length,
    linesAdded: diff.totalAdded,
    linesRemoved: diff.totalRemoved,
  };
}
