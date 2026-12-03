// Structured LLM prompt builder for the AI Developer Review Toolkit.
// The prompt is the product surface: it grounds the model in the exact
// diff and the deterministic findings, and it forbids inventing issues
// that are not visible in the change. No live model call happens here;
// the caller sends the prompt to whatever model the team uses.
import type { ParsedDiff } from "./diff.ts";
import type { Finding } from "./rules.ts";

export const DEFAULT_INSTRUCTIONS = [
  "Review ONLY the added and removed lines shown below.",
  "Cite every issue as file:line. Do not report an issue you cannot point to in the diff.",
  "Do not invent missing context, missing tests, or missing files you cannot see.",
  "Rank issues by real risk to users and data, not by style.",
  "End with one of: APPROVE, NEEDS_REVIEW, BLOCK — and one sentence saying why.",
].join("\n");

export interface PromptOptions {
  instructions?: string;
  template?: string;
  modelHint?: string;
}

function changeSummary(diff: ParsedDiff): string {
  const lines = diff.files.map(
    (f) => `- ${f.path}: +${f.addedLines.length} -${f.removedCount}${f.isTestFile ? " (test)" : ""}`,
  );
  return [
    `Files changed: ${diff.files.length}`,
    `Lines added: ${diff.totalAdded}, lines removed: ${diff.totalRemoved}`,
    ...lines,
  ].join("\n");
}

function findingsSection(findings: Finding[]): string {
  if (findings.length === 0) return "No deterministic findings. The change passed every built-in check.";
  return findings
    .map((f) => `- [${f.severity}] ${f.ruleId} — ${f.file}:${f.lineNo}: ${f.message} — \`${f.snippet}\``)
    .join("\n");
}

const DEFAULT_TEMPLATE = [
  "You are a senior code reviewer for an AI developer-products team.",
  "Review the code change below and return a short, honest review.",
  "",
  "## Change summary",
  "{change_summary}",
  "",
  "## Deterministic findings (already verified by static checks — trust these, do not re-derive them)",
  "{findings}",
  "",
  "## Instructions",
  "{instructions}",
].join("\n");

/** Build the review prompt. Placeholders are replaced; unknown ones are left as-is. */
export function buildReviewPrompt(
  diff: ParsedDiff,
  findings: Finding[],
  opts: PromptOptions = {},
): string {
  const template = opts.template ?? DEFAULT_TEMPLATE;
  const modelHint = opts.modelHint ? `Model: ${opts.modelHint}\n\n` : "";
  return (
    modelHint +
    template
      .replaceAll("{change_summary}", changeSummary(diff))
      .replaceAll("{findings}", findingsSection(findings))
      .replaceAll("{instructions}", opts.instructions ?? DEFAULT_INSTRUCTIONS)
  );
}
