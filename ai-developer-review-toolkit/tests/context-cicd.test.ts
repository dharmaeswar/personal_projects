import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { parseDiff } from "../src/diff.ts";
import {
  PromptRegistry,
  retrieveContext,
  packageKnowledge,
  evaluatePrompt,
} from "../src/context.ts";
import { ciGate, reviewHookPayload } from "../src/cicd.ts";

const CLEAN_DIFF = `diff --git a/src/pay.ts b/src/pay.ts
--- a/src/pay.ts
+++ b/src/pay.ts
@@ -1,2 +1,3 @@
 const total = 10;
+const fee = total * 0.02;
 return total + fee;
diff --git a/tests/pay.test.ts b/tests/pay.test.ts
--- a/tests/pay.test.ts
+++ b/tests/pay.test.ts
@@ -1,1 +1,2 @@
 import assert from "node:assert/strict";
+assert.equal(10 * 0.02, 0.2);
`;

const SECRET_DIFF = `diff --git a/src/pay.ts b/src/pay.ts
--- a/src/pay.ts
+++ b/src/pay.ts
@@ -1,2 +1,3 @@
 const total = 10;
+const apiKey = "sk-live-abc123";
 return total;
`;

describe("prompt registry", () => {
  it("versions templates and renders the active one", () => {
    const registry = new PromptRegistry();
    registry.register("review", "Review {file} for risk.", "first version");
    const v2 = registry.register("review", "Review {file} for risk. Cite file:line.", "added citation rule");
    assert.equal(v2.version, 2);
    assert.equal(registry.latest("review")?.version, 2);
    assert.equal(registry.render("review", { file: "pay.ts" }), "Review pay.ts for risk. Cite file:line.");
    assert.equal(registry.history("review").length, 2);
  });

  it("pinning keeps an old version active after newer ones land", () => {
    const registry = new PromptRegistry();
    registry.register("review", "v1 {file}", "v1");
    registry.register("review", "v2 {file}", "v2");
    assert.equal(registry.pin("review", 1), true);
    assert.equal(registry.active("review")?.version, 1);
    assert.equal(registry.pin("review", 99), false);
    assert.equal(registry.render("missing", {}), undefined);
  });

  it("leaves unknown placeholders as-is", () => {
    const registry = new PromptRegistry();
    registry.register("review", "Review {file} with {unknown}.", "v1");
    assert.equal(registry.render("review", { file: "pay.ts" }), "Review pay.ts with {unknown}.");
  });
});

describe("context retrieval and packaging", () => {
  const sources = [
    { id: "a", title: "CI pipeline guide", text: "The CI pipeline runs tests and builds on every push." },
    { id: "b", title: "Billing notes", text: "Invoices are generated monthly for subscribers." },
    { id: "c", title: "CI caching", text: "CI caching speeds up the pipeline with a warm cache." },
  ];

  it("ranks sources by keyword overlap and reports matched terms", () => {
    const ranked = retrieveContext("CI pipeline caching", sources);
    assert.equal(ranked[0].source.id, "c");
    assert.ok(ranked[0].score > 0.5);
    assert.ok(ranked[0].matchedTerms.includes("caching"));
    assert.equal(ranked.some((r) => r.source.id === "b"), false);
  });

  it("returns nothing for a query with no matching terms", () => {
    assert.deepEqual(retrieveContext("quantum entanglement", sources), []);
    assert.deepEqual(retrieveContext("a", sources), []);
  });

  it("packages within a character budget and names what was dropped", () => {
    const ranked = retrieveContext("CI pipeline", sources);
    const pack = packageKnowledge(ranked, 60);
    assert.ok(pack.usedChars <= 60);
    assert.equal(pack.included.length, 1);
    assert.equal(pack.dropped.length, 1);
    assert.equal(pack.dropped[0].source.id, "c");
  });
});

describe("prompt evaluation", () => {
  const cases = [
    { id: "cite", input: "review pay.ts", expect: ["pay.ts", "APPROVE"], forbid: ["invented"] },
    { id: "short", input: "summarize", expect: ["summary"] },
  ];

  it("passes outputs that contain every expected substring and no forbidden one", () => {
    const result = evaluatePrompt(cases, (input) =>
      input.includes("review") ? "pay.ts reviewed. APPROVE" : "summary of the change",
    );
    assert.equal(result.passed, 2);
    assert.equal(result.passRate, 1);
  });

  it("reports the missing and forbidden substrings per case", () => {
    const result = evaluatePrompt(cases, () => "an invented issue with no file");
    assert.equal(result.passed, 0);
    assert.deepEqual(result.results[0].missing, ["pay.ts", "APPROVE"]);
    assert.deepEqual(result.results[0].forbiddenFound, ["invented"]);
  });
});

describe("CI gate", () => {
  it("passes a clean change with exit code 0", () => {
    const gate = ciGate(parseDiff(CLEAN_DIFF));
    assert.equal(gate.verdict, "PASS");
    assert.equal(gate.exitCode, 0);
    assert.match(gate.summary, /review APPROVE/);
  });

  it("blocks a change with a hardcoded secret, exit code 2", () => {
    const gate = ciGate(parseDiff(SECRET_DIFF));
    assert.equal(gate.verdict, "BLOCK");
    assert.equal(gate.exitCode, 2);
  });

  it("needs review when prompt eval fails but nothing blocks", () => {
    const gate = ciGate(parseDiff(CLEAN_DIFF), {
      promptEval: {
        cases: [{ id: "cite", input: "review", expect: ["APPROVE"] }],
        candidate: () => "no verdict here",
      },
    });
    assert.equal(gate.verdict, "NEEDS_REVIEW");
    assert.equal(gate.exitCode, 1);
    assert.equal(gate.promptEval?.passRate, 0);
  });

  it("builds a review hook payload with findings and verdict", () => {
    const gate = ciGate(parseDiff(SECRET_DIFF), {
      verification: { provenance: "github-copilot", declaredLicenses: ["MIT"] },
    });
    const payload = reviewHookPayload(gate, "pr-123");
    assert.equal(payload.change, "pr-123");
    assert.equal(payload.verdict, "BLOCK");
    assert.equal(payload.exitCode, 2);
    assert.ok(Array.isArray(payload.findings));
    assert.equal((payload.findings as unknown[]).length, 1);
  });
});
