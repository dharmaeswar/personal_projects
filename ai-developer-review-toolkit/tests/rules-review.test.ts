import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { parseDiff } from "../src/diff.ts";
import { BUILTIN_RULES, scanFile } from "../src/rules.ts";
import { reviewChange } from "../src/review.ts";

function fileWith(lines: string[]) {
  return {
    path: "src/pay.ts",
    addedLines: lines.map((text, i) => ({ lineNo: i + 1, text })),
    removedCount: 0,
    isNewFile: false,
    isTestFile: false,
  };
}

describe("rules", () => {
  it("flags a hardcoded secret as block", () => {
    const f = scanFile(fileWith(['const apiKey = "sk-live-abc123";']), BUILTIN_RULES);
    assert.equal(f.length, 1);
    assert.equal(f[0].ruleId, "hardcoded-secret");
    assert.equal(f[0].severity, "block");
  });

  it("flags eval as block and console.log as warn", () => {
    const f = scanFile(fileWith(["eval(userInput);", 'console.log("hi");']), BUILTIN_RULES);
    assert.deepEqual(
      f.map((x) => x.ruleId),
      ["dynamic-eval", "debug-output"],
    );
  });

  it("flags string-built SQL as block", () => {
    const f = scanFile(
      fileWith(['const q = "SELECT * FROM users WHERE id = " + userId;']),
      BUILTIN_RULES,
    );
    assert.ok(f.some((x) => x.ruleId === "string-built-sql"));
  });

  it("flags TODO as warn and leaves clean code alone", () => {
    const f = scanFile(fileWith(["// TODO: handle retry", "return ok;"]), BUILTIN_RULES);
    assert.equal(f.length, 1);
    assert.equal(f[0].ruleId, "todo-left");
  });

  it("flags lines over 120 chars as info", () => {
    const f = scanFile(fileWith(["x".repeat(121)]), BUILTIN_RULES);
    assert.equal(f.length, 1);
    assert.equal(f[0].severity, "info");
  });
});

describe("reviewChange", () => {
  it("BLOCKs on a blocking finding and scores at least 40", () => {
    const d = parseDiff(
      ["+++ b/src/pay.ts", "@@ -1,1 +1,2 @@", " ok", '+const password = "hunter2";', ""].join("\n"),
    );
    const r = reviewChange(d);
    assert.equal(r.verdict, "BLOCK");
    assert.ok(r.riskScore >= 40);
    assert.ok(r.reasons[0].includes("hardcoded-secret"));
  });

  it("APPROVEs a small clean change with a test file", () => {
    const d = parseDiff(
      [
        "+++ b/src/pay.ts",
        "@@ -1,1 +1,2 @@",
        " ok",
        "+return total;",
        "+++ b/src/pay.test.ts",
        "@@ -1,1 +1,2 @@",
        " ok",
        '+it("totals", () => {});',
        "",
      ].join("\n"),
    );
    const r = reviewChange(d);
    assert.equal(r.verdict, "APPROVE");
    assert.equal(r.riskScore, 0);
  });

  it("NEEDS_REVIEW when source changes with no test file", () => {
    const d = parseDiff(
      ["+++ b/src/pay.ts", "@@ -1,1 +1,2 @@", " ok", "+return total;", ""].join("\n"),
    );
    const r = reviewChange(d);
    assert.equal(r.verdict, "NEEDS_REVIEW");
    assert.ok(r.reasons.some((x) => x.includes("no test file")));
  });

  it("suggests reviewers from the longest matching owner prefix", () => {
    const d = parseDiff(
      ["+++ b/src/payments/pay.ts", "@@ -1,1 +1,2 @@", " ok", "+return total;", ""].join("\n"),
    );
    const r = reviewChange(d, {
      owners: { "src/": ["team-a"], "src/payments/": ["payments-team"] },
    });
    assert.deepEqual(r.suggestedReviewers, ["payments-team"]);
  });
});
