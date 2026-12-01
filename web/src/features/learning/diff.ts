// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Thay đổi gì" part of a proposal card (round 11, H4): the server sends a unified diff
// (difflib); the card colours each line and the approve dialog counts them.

export type DiffKind = 'add' | 'del' | 'ctx' | 'hunk';

export interface DiffLine {
  kind: DiffKind;
  text: string;
}

/** Lines of a unified diff, without its "---"/"+++" file headers. */
export function parseDiff(diff: string): DiffLine[] {
  const lines = diff.split('\n');
  if (lines.length > 0 && lines[lines.length - 1] === '') lines.pop();
  const out: DiffLine[] = [];
  // A diff with no "@@" line is all change lines (a hand-made one, as in tests).
  let inHunk = !lines.some((line) => line.startsWith('@@'));
  for (const raw of lines) {
    const line = raw.endsWith('\r') ? raw.slice(0, -1) : raw;
    if (line.startsWith('@@')) {
      inHunk = true;
      out.push({ kind: 'hunk', text: line });
    } else if (!inHunk) {
      // Before the first hunk only the file headers come ("--- a/x", "+++ b/x").
      if (!line.startsWith('--- ') && !line.startsWith('+++ ')) out.push({ kind: 'ctx', text: line });
    } else if (line.startsWith('+')) {
      out.push({ kind: 'add', text: line.slice(1) });
    } else if (line.startsWith('-')) {
      out.push({ kind: 'del', text: line.slice(1) });
    } else {
      out.push({ kind: 'ctx', text: line.startsWith(' ') ? line.slice(1) : line });
    }
  }
  return out;
}

/** How many lines the change adds and removes. */
export function countChanges(lines: DiffLine[]): { added: number; removed: number } {
  let added = 0;
  let removed = 0;
  for (const line of lines) {
    if (line.kind === 'add') added += 1;
    else if (line.kind === 'del') removed += 1;
  }
  return { added, removed };
}
