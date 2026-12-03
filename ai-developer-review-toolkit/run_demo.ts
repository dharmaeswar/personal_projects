// Demo: review the sample change in examples/sample.diff and print the
// Markdown report plus the LLM prompt that would be sent for it.
import { readFileSync } from "node:fs";
import { parseDiff } from "./src/diff.ts";
import { reviewChange } from "./src/review.ts";
import { reportMarkdown } from "./src/report.ts";
import { buildReviewPrompt } from "./src/prompt.ts";

const diff = parseDiff(readFileSync(new URL("./examples/sample.diff", import.meta.url), "utf8"));
const review = reviewChange(diff, {
  owners: { "src/payments/": ["payments-team"], "src/": ["platform-team"] },
});

console.log(reportMarkdown(review));
console.log("\n--- LLM prompt ---\n");
console.log(buildReviewPrompt(diff, review.findings));
console.log(`\nVerdict: ${review.verdict} (exit code would be ${review.verdict === "BLOCK" ? 2 : 0})`);
