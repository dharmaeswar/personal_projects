"""Static checks for MATLAB control scripts used on tool software.

Parses a .m source text and reports findings with line numbers:
  - unmatched block openers (function/if/for/while/switch/try) or
    stray ``end`` statements,
  - ``eval(`` calls (dynamic code execution is banned on tool code),
  - ``clear all`` inside a function (wipes the caller's workspace),
  - identifiers used in expressions but never assigned anywhere in
    the file (likely a typo or a missing input).

The checker is deliberately conservative: a name followed by ``(``
is treated as a function call, known MATLAB built-ins are ignored,
and only names that are never assigned at all are flagged, so
ordering inside the file cannot produce a false positive.
"""

import re

BLOCK_OPENERS = {"function", "if", "for", "while", "switch", "try"}
BLOCK_MID = {"else", "elseif", "case", "otherwise", "catch"}
KEYWORDS = BLOCK_OPENERS | BLOCK_MID | {
    "end", "return", "break", "continue", "global", "persistent",
    "classdef", "properties", "methods", "events", "enumeration",
}

# Common MATLAB built-ins / functions: never treated as variables.
BUILTINS = {
    "disp", "fprintf", "sprintf", "zeros", "ones", "eye", "rand",
    "randn", "length", "size", "numel", "mean", "std", "max", "min",
    "sum", "plot", "figure", "xlabel", "ylabel", "title", "load",
    "save", "input", "error", "warning", "assert", "isa",
    "isnumeric", "isempty", "find", "sort", "linspace", "logspace",
    "abs", "sqrt", "exp", "log", "sin", "cos", "tan", "pi", "true",
    "false", "struct", "cell", "table", "readmatrix", "writematrix",
    "fopen", "fclose", "exist", "clear", "clc", "close", "hold",
    "grid", "legend", "subplot", "polyfit", "polyval", "fft",
    "ifft", "ode45", "nargin", "nargout", "varargin", "varargout",
    "str2double", "num2str", "char", "string", "double", "single",
    "int32", "uint8", "logical", "cellfun", "arrayfun", "feval",
    "eval", "addpath", "pwd", "dir", "tic", "toc", "pause", "all",
    "any",
}

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _strip_strings(line):
    """Replace single-quoted string literals with spaces.

    MATLAB escapes a quote inside a string by doubling it ('').
    Identifiers inside string literals are data, not variable uses.
    """
    out = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "'":
            out.append(" ")
            i += 1
            while i < len(line):
                if line[i] == "'":
                    if i + 1 < len(line) and line[i + 1] == "'":
                        out.append("  ")
                        i += 2
                        continue
                    out.append(" ")
                    i += 1
                    break
                out.append(" ")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _strip_comment(line):
    """Remove a % comment, keeping % inside single-quoted strings."""
    in_string = False
    for i, ch in enumerate(line):
        if ch == "'":
            in_string = not in_string
        elif ch == "%" and not in_string:
            return line[:i]
    return line


def _first_word(code):
    match = IDENT.match(code.lstrip())
    return match.group(0) if match else ""


def check_script(text):
    """Check MATLAB source text. Returns a list of finding dicts.

    Each finding: {"line": int, "code": str, "severity": str,
    "message": str}. Severities: "error" for unmatched blocks,
    "warning" for the rest.
    """
    findings = []
    lines = text.splitlines()
    stack = []  # (block keyword, line number)
    in_function = False
    assigned = set()
    used = {}  # name -> first line used

    for lineno, raw in enumerate(lines, start=1):
        code = _strip_strings(_strip_comment(raw)).strip()
        if not code:
            continue
        word = _first_word(code)

        if word == "function":
            in_function = True
            stack.append(("function", lineno))
            # Function inputs/outputs count as assigned.
            bracket = re.search(r"\(([^)]*)\)", code)
            if bracket:
                for name in IDENT.findall(bracket.group(1)):
                    assigned.add(name)
            outputs = re.search(r"^\s*function\s+(?:\[([^\]]*)\]|(\w+))\s*=",
                                raw)
            if outputs:
                group = outputs.group(1) or outputs.group(2)
                for name in IDENT.findall(group):
                    assigned.add(name)
            continue

        if word in BLOCK_OPENERS:
            stack.append((word, lineno))
        elif word == "end":
            if stack:
                stack.pop()
            else:
                findings.append({
                    "line": lineno, "code": "STRAY_END",
                    "severity": "error",
                    "message": "end with no matching block opener",
                })
            continue

        if word == "for":
            loop_var = re.search(r"for\s+(\w+)\s*=", code)
            if loop_var:
                assigned.add(loop_var.group(1))

        if "eval(" in code.replace(" ", ""):
            findings.append({
                "line": lineno, "code": "EVAL_CALL",
                "severity": "warning",
                "message": "eval() executes dynamic code; rewrite "
                           "with explicit calls",
            })

        if in_function and re.search(r"\bclear\s+all\b", code):
            findings.append({
                "line": lineno, "code": "CLEAR_ALL",
                "severity": "warning",
                "message": "clear all inside a function wipes the "
                           "caller's workspace",
            })

        # Assignment: names on the left of a top-level = are assigned.
        assign = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*"
                          r"[A-Za-z_][A-Za-z0-9_]*)*)\s*=", code)
        if assign:
            for name in IDENT.findall(assign.group(1)):
                assigned.add(name)
            rhs = code[assign.end():]
        else:
            rhs = code

        # Uses: identifiers in the rest of the line, excluding names
        # followed by ( (function calls) and keywords / built-ins.
        for match in IDENT.finditer(rhs):
            name = match.group(0)
            if name in KEYWORDS or name in BUILTINS:
                continue
            rest = rhs[match.end():].lstrip()
            if rest.startswith("("):
                continue
            if name not in assigned and name not in used:
                used[name] = lineno

    for word, lineno in stack:
        findings.append({
            "line": lineno, "code": "UNCLOSED_BLOCK",
            "severity": "error",
            "message": "%s block opened here is never closed with end"
                       % word,
        })

    for name, lineno in sorted(used.items(), key=lambda kv: kv[1]):
        if name not in assigned:
            findings.append({
                "line": lineno, "code": "UNDEFINED_VARIABLE",
                "severity": "warning",
                "message": "variable '%s' is used but never assigned "
                           "in this file" % name,
            })

    findings.sort(key=lambda f: (f["line"], f["code"]))
    return findings


def summarize(findings):
    """Count findings by severity: {"errors": int, "warnings": int}."""
    return {
        "errors": sum(1 for f in findings if f["severity"] == "error"),
        "warnings": sum(1 for f in findings
                        if f["severity"] == "warning"),
    }
