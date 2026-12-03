import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { parseDiff } from "../src/diff.ts";

const SAMPLE = [
  "diff --git a/src/auth.ts b/src/auth.ts",
  "--- a/src/auth.ts",
  "+++ b/src/auth.ts",
  "@@ -10,3 +10,5 @@ export function login() {",
  " const user = loadUser();",
  "+const apiKey = \"sk-live-abc123\";",
  "+console.log(\"login\", user);",
  " return user;",
  "diff --git a/src/auth.test.ts b/src/auth.test.ts",
  "--- a/src/auth.test.ts",
  "+++ b/src/auth.test.ts",
  "@@ -1,1 +1,2 @@ import { login } from \"./auth\";",
  " import { login } from \"./auth\";",
  "+it(\"logs in\", () => {});",
  "",
].join("\n");

describe("parseDiff", () => {
  it("finds both files with added lines and numbers", () => {
    const d = parseDiff(SAMPLE);
    assert.equal(d.files.length, 2);
    assert.equal(d.files[0].path, "src/auth.ts");
    assert.equal(d.files[0].addedLines.length, 2);
    assert.equal(d.files[0].addedLines[0].lineNo, 11);
    assert.equal(d.files[0].addedLines[0].text, 'const apiKey = "sk-live-abc123";');
    assert.equal(d.files[0].removedCount, 0);
    assert.equal(d.totalAdded, 3);
  });

  it("marks test files", () => {
    const d = parseDiff(SAMPLE);
    assert.equal(d.files[0].isTestFile, false);
    assert.equal(d.files[1].isTestFile, true);
  });

  it("returns empty for an empty diff", () => {
    const d = parseDiff("");
    assert.equal(d.files.length, 0);
    assert.equal(d.totalAdded, 0);
  });

  it("counts removed lines without shifting added line numbers wrongly", () => {
    const diff = [
      "+++ b/x.ts",
      "@@ -1,3 +1,2 @@",
      "-old line",
      " kept",
      "+new line",
      "",
    ].join("\n");
    const d = parseDiff(diff);
    assert.equal(d.files[0].addedLines[0].lineNo, 2);
    assert.equal(d.files[0].removedCount, 1);
  });
});
