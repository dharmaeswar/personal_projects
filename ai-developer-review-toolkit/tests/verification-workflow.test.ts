// Tests for AI-generated code verification and the agent workflow.
import test from "node:test";
import assert from "node:assert/strict";
import { parseDiff } from "../src/diff.ts";
import { verifyGeneratedCode } from "../src/verification.ts";
import { AgentMemory, runAgentWorkflow, type AgentTool, type WorkflowStep } from "../src/agent_workflow.ts";

const CLEAN_DIFF = `diff --git a/src/api/orders.ts b/src/api/orders.ts
--- a/src/api/orders.ts
+++ b/src/api/orders.ts
@@ -1,3 +1,4 @@ import { loadOrder } from "./store";
 import { loadOrder } from "./store";
+export function orderTotal(id: string) { return loadOrder(id).total; }
diff --git a/src/api/orders.test.ts b/src/api/orders.test.ts
--- a/src/api/orders.test.ts
+++ b/src/api/orders.test.ts
@@ -1,2 +1,3 @@ import { orderTotal } from "./orders";
 import { orderTotal } from "./orders";
+it("returns the order total", () => {});
`;

const SECRET_DIFF = `diff --git a/src/api/orders.ts b/src/api/orders.ts
--- a/src/api/orders.ts
+++ b/src/api/orders.ts
@@ -1,3 +1,4 @@ import { loadOrder } from "./store";
 import { loadOrder } from "./store";
+  const apiKey = "sk-live-9f2c41ab";
diff --git a/src/api/orders.test.ts b/src/api/orders.test.ts
--- a/src/api/orders.test.ts
+++ b/src/api/orders.test.ts
@@ -1,2 +1,3 @@ import { orderTotal } from "./orders";
 import { orderTotal } from "./orders";
+it("returns the order total", () => {});
`;

test("verification", async (t) => {
  await t.test("PASSes clean Copilot code with tests and declared MIT license", () => {
    const r = verifyGeneratedCode(parseDiff(CLEAN_DIFF), {
      provenance: "github-copilot",
      declaredLicenses: ["MIT"],
    });
    assert.equal(r.verdict, "PASS");
    assert.ok(r.checks.every((c) => c.status === "pass"));
  });

  await t.test("BLOCKs generated code with a hardcoded secret", () => {
    const r = verifyGeneratedCode(parseDiff(SECRET_DIFF), { provenance: "azure-ai" });
    assert.equal(r.verdict, "BLOCK");
    assert.equal(r.checks.find((c) => c.id === "security")?.status, "fail");
    assert.equal(r.checks.find((c) => c.id === "correctness")?.status, "fail");
  });

  await t.test("NEEDS_REVIEW when provenance is undeclared", () => {
    const r = verifyGeneratedCode(parseDiff(CLEAN_DIFF), { provenance: "unknown" });
    assert.equal(r.verdict, "NEEDS_REVIEW");
    assert.equal(r.checks.find((c) => c.id === "provenance")?.status, "fail");
  });

  await t.test("NEEDS_REVIEW on a license outside the allowlist", () => {
    const r = verifyGeneratedCode(parseDiff(CLEAN_DIFF), {
      provenance: "github-copilot",
      declaredLicenses: ["GPL-3.0"],
    });
    assert.equal(r.verdict, "NEEDS_REVIEW");
    assert.equal(r.checks.find((c) => c.id === "licensing")?.status, "fail");
  });

  await t.test("fails test adequacy when source changes with no test file", () => {
    const noTest = CLEAN_DIFF.split("diff --git a/src/api/orders.test.ts")[0];
    const r = verifyGeneratedCode(parseDiff(noTest), { provenance: "human" });
    assert.equal(r.checks.find((c) => c.id === "test-adequacy")?.status, "fail");
    assert.notEqual(r.verdict, "PASS");
  });

  await t.test("warns on files outside the allowed layers", () => {
    const outside = CLEAN_DIFF.replaceAll("src/api/orders.ts", "scripts/deploy.sh");
    const r = verifyGeneratedCode(parseDiff(outside), { provenance: "human" });
    assert.equal(r.checks.find((c) => c.id === "architectural-fit")?.status, "warn");
    assert.equal(r.verdict, "NEEDS_REVIEW");
  });
});

const TOOLS: AgentTool[] = [
  { name: "read_file", scopes: ["read"], handler: (input) => `read:${String(input)}` },
  {
    name: "apply_patch",
    scopes: ["write"],
    handler: (input) => `patched:${String(input)}`,
  },
];

const STEPS: WorkflowStep[] = [
  { id: "read", tool: "read_file", input: "src/api/orders.ts", consequential: false },
  { id: "patch", tool: "apply_patch", input: "src/api/orders.ts", consequential: true },
];

test("agent workflow", async (t) => {
  await t.test("executes read steps and skips unapproved consequential steps", () => {
    const r = runAgentWorkflow(STEPS, TOOLS, { callerScopes: ["read", "write"] });
    assert.equal(r.executed, 1);
    assert.equal(r.skipped, 1);
    assert.equal(r.traces[1].reason, "Consequential step awaiting human approval");
    assert.equal(r.memory.read, "read:src/api/orders.ts");
    assert.equal(r.memory.patch, undefined);
  });

  await t.test("executes a consequential step once a human approves it", () => {
    const r = runAgentWorkflow(STEPS, TOOLS, {
      callerScopes: ["read", "write"],
      approvals: new Set(["patch"]),
    });
    assert.equal(r.executed, 2);
    assert.equal(r.memory.patch, "patched:src/api/orders.ts");
  });

  await t.test("blocks a step when the caller lacks the tool scope", () => {
    const r = runAgentWorkflow(STEPS, TOOLS, { callerScopes: ["read"] });
    assert.equal(r.blocked, 1);
    assert.match(r.traces[1].reason, /Missing scope/);
  });

  await t.test("blocks a step for an unknown tool", () => {
    const r = runAgentWorkflow(
      [{ id: "x", tool: "nope", input: null, consequential: false }],
      TOOLS,
      { callerScopes: ["read"] },
    );
    assert.equal(r.blocked, 1);
    assert.match(r.traces[0].reason, /Unknown tool/);
  });

  await t.test("memory drops the oldest entries past capacity", () => {
    const memory = new AgentMemory(2);
    memory.remember("a", 1);
    memory.remember("b", 2);
    memory.remember("c", 3);
    assert.equal(memory.recall("a"), undefined);
    assert.equal(memory.recall("c"), 3);
  });
});
