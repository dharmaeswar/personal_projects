import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { parseDiff } from "../src/diff.ts";
import { buildReviewPrompt } from "../src/prompt.ts";
import { ExtensionRegistry } from "../src/extensions.ts";
import { BUILTIN_RULES, scanFile } from "../src/rules.ts";
import { reviewChange } from "../src/review.ts";
import { reportJson, reportMarkdown } from "../src/report.ts";

const DIFF = [
  "+++ b/src/pay.ts",
  "@@ -1,1 +1,2 @@",
  " ok",
  '+const password = "hunter2";',
  "",
].join("\n");

describe("prompt", () => {
  it("grounds the prompt in the diff and the findings, and forbids invention", () => {
    const d = parseDiff(DIFF);
    const findings = d.files.flatMap((f) => scanFile(f, BUILTIN_RULES));
    const p = buildReviewPrompt(d, findings);
    assert.match(p, /src\/pay\.ts:2/);
    assert.match(p, /hardcoded-secret/);
    assert.match(p, /Do not invent/);
    assert.match(p, /Lines added: 1/);
  });

  it("uses a registered custom template when one is given", () => {
    const d = parseDiff(DIFF);
    const p = buildReviewPrompt(d, [], {
      template: "CUSTOM {change_summary} | {findings} | {instructions}",
    });
    assert.match(p, /^CUSTOM Files changed: 1/);
    assert.match(p, /No deterministic findings/);
  });
});

describe("extensions", () => {
  it("registers and replaces a custom rule by id", () => {
    const reg = new ExtensionRegistry();
    reg.registerRule({
      id: "no-foo",
      severity: "warn",
      message: "foo is banned here",
      test: (t) => t.includes("foo"),
    });
    reg.registerRule({
      id: "no-foo",
      severity: "block",
      message: "foo is banned here, seriously",
      test: (t) => t.includes("foo"),
    });
    assert.equal(reg.getRules().length, 1);
    assert.equal(reg.getRules()[0].severity, "block");
  });

  it("a custom rule flows into a review", () => {
    const reg = new ExtensionRegistry();
    reg.registerRule({
      id: "no-foo",
      severity: "block",
      message: "foo is banned here",
      test: (t) => t.includes("foo"),
    });
    const d = parseDiff(
      ["+++ b/src/a.ts", "@@ -1,1 +1,2 @@", " ok", "+const foo = 1;", ""].join("\n"),
    );
    const r = reviewChange(d, { rules: [...BUILTIN_RULES, ...reg.getRules()] });
    assert.equal(r.verdict, "BLOCK");
    assert.ok(r.findings.some((f) => f.ruleId === "no-foo"));
  });

  it("stores and lists prompt templates", () => {
    const reg = new ExtensionRegistry();
    reg.registerPromptTemplate({ name: "short", template: "{findings}" });
    assert.deepEqual(reg.listPromptTemplates(), ["short"]);
    assert.equal(reg.getPromptTemplate("short")?.name, "short");
  });
});

describe("report", () => {
  it("markdown names the verdict, score and finding; json parses", () => {
    const d = parseDiff(DIFF);
    const r = reviewChange(d);
    const md = reportMarkdown(r);
    assert.match(md, /# Change review — BLOCK/);
    assert.match(md, /Risk score: \*\*50\/100\*\*/);
    assert.match(md, /hardcoded-secret/);
    const parsed = JSON.parse(reportJson(r)) as { verdict: string };
    assert.equal(parsed.verdict, "BLOCK");
  });
});
