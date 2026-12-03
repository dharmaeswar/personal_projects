// Deterministic review rules for the AI Developer Review Toolkit.
// Every rule is a pure function over an added line: no model call, no
// network, no guessing. Findings always carry file, line and the rule id
// that produced them, so a reviewer (human or LLM) can verify each one.
import type { DiffFile } from "./diff.ts";

export type Severity = "block" | "warn" | "info";

export interface Finding {
  ruleId: string;
  severity: Severity;
  file: string;
  lineNo: number;
  message: string;
  snippet: string;
}

export interface Rule {
  id: string;
  severity: Severity;
  message: string;
  /** Return true when the added line trips this rule. */
  test: (text: string, file: DiffFile) => boolean;
}

const SECRET =
  /(api[_-]?key|password|passwd|secret|private[_-]?key|access[_-]?token)\s*[:=]\s*['"][^'"]{4,}['"]/i;
const EVAL_EXEC = /\b(eval|exec|child_process\s*\.\s*exec|Function\s*\()\s*\(/;
const SQL_CONCAT = /(['"]\s*\+\s*\w+|\+\s*\w+\s*\+\s*['"]).*?(select|insert|update|delete)\s/i;
const DEBUG_PRINT = /\b(console\.(log|debug|info)|print\s*\(|debugger\b)/;
const TODO = /\b(TODO|FIXME|XXX|HACK)\b/;
const LONG_LINE = 120;

export const BUILTIN_RULES: Rule[] = [
  {
    id: "hardcoded-secret",
    severity: "block",
    message: "Looks like a hardcoded credential in an added line",
    test: (text) => SECRET.test(text),
  },
  {
    id: "dynamic-eval",
    severity: "block",
    message: "eval / exec / Function() on added code runs a string as code",
    test: (text) => EVAL_EXEC.test(text),
  },
  {
    id: "string-built-sql",
    severity: "block",
    message: "SQL built by string concatenation is an injection risk",
    test: (text) => SQL_CONCAT.test(text) || /SELECT .*\+/.test(text),
  },
  {
    id: "debug-output",
    severity: "warn",
    message: "Debug output (console.log / print / debugger) left in added code",
    test: (text) => DEBUG_PRINT.test(text),
  },
  {
    id: "todo-left",
    severity: "warn",
    message: "TODO / FIXME marker left in added code",
    test: (text) => TODO.test(text),
  },
  {
    id: "long-line",
    severity: "info",
    message: `Added line is longer than ${LONG_LINE} characters`,
    test: (text) => text.length > LONG_LINE,
  },
];

/** Run rules over every added line of a parsed diff. */
export function scanFile(file: DiffFile, rules: Rule[]): Finding[] {
  const findings: Finding[] = [];
  for (const added of file.addedLines) {
    for (const rule of rules) {
      if (rule.test(added.text, file)) {
        findings.push({
          ruleId: rule.id,
          severity: rule.severity,
          file: file.path,
          lineNo: added.lineNo,
          message: rule.message,
          snippet: added.text.trim().slice(0, 160),
        });
      }
    }
  }
  return findings;
}
