// CLI for the AI Developer Review Toolkit.
//   node src/cli.ts analyze <diff-file> [--format md|json] [--owners owners.json] [--prompt]
// Exit code 2 when the verdict is BLOCK, 0 otherwise. No network, no model call.
import { readFileSync } from "node:fs";
import { parseDiff } from "./diff.ts";
import { reviewChange } from "./review.ts";
import { reportJson, reportMarkdown } from "./report.ts";
import { buildReviewPrompt } from "./prompt.ts";

function usage(): never {
  console.error(
    "Usage: node src/cli.ts analyze <diff-file> [--format md|json] [--owners owners.json] [--prompt]",
  );
  process.exit(1);
}

const args = process.argv.slice(2);
if (args[0] !== "analyze" || !args[1]) usage();

const diffFile = args[1];
let format = "md";
let owners: Record<string, string[]> = {};
let showPrompt = false;

for (let i = 2; i < args.length; i++) {
  if (args[i] === "--format" && args[i + 1]) format = args[++i];
  else if (args[i] === "--owners" && args[i + 1]) {
    owners = JSON.parse(readFileSync(args[++i], "utf8")) as Record<string, string[]>;
  } else if (args[i] === "--prompt") showPrompt = true;
  else usage();
}

const diff = parseDiff(readFileSync(diffFile, "utf8"));
const review = reviewChange(diff, { owners });

if (showPrompt) {
  console.log(buildReviewPrompt(diff, review.findings));
  console.log("\n---\n");
}
console.log(format === "json" ? reportJson(review) : reportMarkdown(review));
process.exit(review.verdict === "BLOCK" ? 2 : 0);
