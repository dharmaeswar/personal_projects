// Markdown and JSON reports for the AI Developer Review Toolkit.
import type { ReviewResult } from "./review.ts";

export function reportMarkdown(review: ReviewResult): string {
  const lines = [
    `# Change review — ${review.verdict}`,
    "",
    `Risk score: **${review.riskScore}/100** — ${review.filesChanged} file(s), +${review.linesAdded} / -${review.linesRemoved} lines.`,
    "",
    "## Why",
    ...review.reasons.map((r) => `- ${r}`),
    "",
  ];
  if (review.findings.length > 0) {
    lines.push("## Findings");
    for (const f of review.findings) {
      lines.push(`- [${f.severity}] ${f.ruleId} — ${f.file}:${f.lineNo}: ${f.message}`);
      lines.push(`  \`${f.snippet}\``);
    }
    lines.push("");
  }
  if (review.suggestedReviewers.length > 0) {
    lines.push(`Suggested reviewers: ${review.suggestedReviewers.join(", ")}`, "");
  }
  return lines.join("\n");
}

export function reportJson(review: ReviewResult): string {
  return JSON.stringify(review, null, 2);
}
