// Unified-diff parsing for the AI Developer Review Toolkit.
// Parses a unified diff into per-file changes with added-line numbers,
// so deterministic checks and LLM prompts can cite exact file:line pairs.
export interface AddedLine {
  lineNo: number;
  text: string;
}

export interface DiffFile {
  path: string;
  addedLines: AddedLine[];
  removedCount: number;
  isNewFile: boolean;
  isTestFile: boolean;
}

export interface ParsedDiff {
  files: DiffFile[];
  totalAdded: number;
  totalRemoved: number;
}

const TEST_PATH = /(^|\/)(test|tests|__tests__|spec)(_|\/|\.)/i;

export function isTestPath(path: string): boolean {
  return TEST_PATH.test(path) || /\.test\.[cm]?[jt]s$/.test(path) || /\.spec\.[cm]?[jt]s$/.test(path);
}

/** Parse a unified diff. Lines that cannot be parsed are skipped, never fatal. */
export function parseDiff(diffText: string): ParsedDiff {
  const files: DiffFile[] = [];
  let current: DiffFile | null = null;
  let newLineNo = 0;

  for (const raw of diffText.split("\n")) {
    const line = raw.replace(/\r$/, "");
    if (line.startsWith("diff --git ")) {
      current = null;
      continue;
    }
    if (line.startsWith("+++ ")) {
      const path = line.slice(4).trim().replace(/^b\//, "");
      current = {
        path,
        addedLines: [],
        removedCount: 0,
        isNewFile: false,
        isTestFile: isTestPath(path),
      };
      files.push(current);
      continue;
    }
    if (line.startsWith("--- ")) continue;
    if (line.startsWith("@@ ")) {
      const m = /@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
      newLineNo = m ? parseInt(m[1], 10) : 1;
      continue;
    }
    if (!current) continue;
    if (line.startsWith("+") && !line.startsWith("+++")) {
      current.addedLines.push({ lineNo: newLineNo, text: line.slice(1) });
      newLineNo += 1;
    } else if (line.startsWith("-") && !line.startsWith("---")) {
      current.removedCount += 1;
    } else if (line.startsWith(" ") || line === "") {
      newLineNo += 1;
    }
  }

  for (const f of files) {
    if (f.addedLines.length > 0 && f.removedCount === 0) {
      // Heuristic only; a pure-addition file is usually new, but a file
      // header is the reliable signal, so callers should not rely on this.
      f.isNewFile = false;
    }
  }

  return {
    files,
    totalAdded: files.reduce((n, f) => n + f.addedLines.length, 0),
    totalRemoved: files.reduce((n, f) => n + f.removedCount, 0),
  };
}
