// Demo: review the sample change in examples/sample.diff and print the
// Markdown report plus the LLM prompt that would be sent for it.
import { readFileSync } from "node:fs";
import { parseDiff } from "./src/diff.ts";
import { reviewChange } from "./src/review.ts";
import { reportMarkdown } from "./src/report.ts";
import { buildReviewPrompt } from "./src/prompt.ts";
import { buildQuickstart } from "./src/quickstart.ts";
import { summarizeFeedback, improvementBacklog } from "./src/feedback.ts";
import { verifyGeneratedCode } from "./src/verification.ts";
import { runAgentWorkflow } from "./src/agent_workflow.ts";

const diff = parseDiff(readFileSync(new URL("./examples/sample.diff", import.meta.url), "utf8"));
const review = reviewChange(diff, {
  owners: { "src/payments/": ["payments-team"], "src/": ["platform-team"] },
});

console.log(reportMarkdown(review));
console.log("\n--- LLM prompt ---\n");
console.log(buildReviewPrompt(diff, review.findings));
console.log(`\nVerdict: ${review.verdict} (exit code would be ${review.verdict === "BLOCK" ? 2 : 0})`);

console.log("\n--- Quickstart: first call for a new developer ---\n");
const quickstart = buildQuickstart({
  name: "Search the web",
  method: "POST",
  path: "/v1/search",
  baseUrl: "https://api.parallel.ai",
  auth: "api-key",
  description: "Run a web search and get structured results back.",
  exampleBody: { objective: "Find the Parallel pricing page", max_results: 5 },
  exampleResponse: { results: [{ title: "Pricing", url: "https://parallel.ai/pricing" }] },
});
console.log(quickstart.markdown);

console.log("\n--- Developer feedback → improvement backlog ---\n");
const feedback = [
  { developer: "dev-a", area: "onboarding", rating: 2, tags: ["unclear-errors", "slow-first-call"] },
  { developer: "dev-b", area: "onboarding", rating: 3, tags: ["unclear-errors"] },
  { developer: "dev-c", area: "billing", rating: 5, tags: ["clear-invoice"] },
];
console.log(JSON.stringify(summarizeFeedback(feedback), null, 2));
console.log(JSON.stringify(improvementBacklog(feedback), null, 2));

console.log("\n--- AI-generated code verification (provenance, licensing, correctness, security, tests, fit) ---\n");
const verification = verifyGeneratedCode(diff, { provenance: "github-copilot", declaredLicenses: ["MIT"] });
console.log(`Verification verdict: ${verification.verdict}`);
for (const c of verification.checks) console.log(`  [${c.status}] ${c.label}: ${c.detail}`);

console.log("\n--- Agent workflow: tools, memory, human approval ---\n");
const workflow = runAgentWorkflow(
  [
    { id: "read", tool: "read_file", input: "src/payments/checkout.ts", consequential: false },
    { id: "patch", tool: "apply_patch", input: "src/payments/checkout.ts", consequential: true },
  ],
  [
    { name: "read_file", scopes: ["read"], handler: (input) => `read:${String(input)}` },
    { name: "apply_patch", scopes: ["write"], handler: (input) => `patched:${String(input)}` },
  ],
  { callerScopes: ["read", "write"] },
);
for (const trace of workflow.traces) console.log(`  ${trace.stepId}: ${trace.status} — ${trace.reason}`);
console.log("  (the patch step stays skipped until a human approves it; re-run with approvals: new Set([\"patch\"]))");

console.log("\n--- Context engineering: prompt registry, retrieval, packaging, evaluation ---\n");
import { PromptRegistry, retrieveContext, packageKnowledge, evaluatePrompt } from "./src/context.ts";
import { ciGate } from "./src/cicd.ts";
const registry = new PromptRegistry();
registry.register("review", "Review {file} for risk. Cite file:line.", "first version");
registry.register("review", "Review {file} for risk. Cite file:line. Do not invent issues.", "added anti-invention rule");
registry.pin("review", 1);
console.log(`Active prompt v${registry.active("review")?.version}: ${registry.render("review", { file: "src/pay.ts" })}`);
const sources = [
  { id: "ci-guide", title: "CI pipeline guide", text: "The CI pipeline runs tests and builds on every push." },
  { id: "billing", title: "Billing notes", text: "Invoices are generated monthly for subscribers." },
];
const ranked = retrieveContext("CI pipeline", sources);
const pack = packageKnowledge(ranked, 200);
console.log(`Retrieved ${ranked.length} source(s); packaged ${pack.included.length}, dropped ${pack.dropped.length} (${pack.usedChars}/${pack.budgetChars} chars).`);
const evalResult = evaluatePrompt(
  [{ id: "cite", input: "review pay.ts", expect: ["pay.ts", "APPROVE"] }],
  () => "pay.ts reviewed. APPROVE",
);
console.log(`Prompt eval: ${evalResult.passed}/${evalResult.passed + evalResult.failed} passed.`);

console.log("\n--- CI gate: one verdict and exit code for the pipeline ---\n");
const gate = ciGate(diff, { verification: { provenance: "github-copilot", declaredLicenses: ["MIT"] } });
console.log(`Gate: ${gate.verdict} (exit ${gate.exitCode}) — ${gate.summary}`);
