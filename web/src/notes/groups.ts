// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Second Brain groups and colours. The filter buttons are the top folders (round 9, G5); a
// note's colour is its nearest parent folder, like ma_nguon-mau (round 9, G2). The colours are
// fixed hues (the project colours, 3:1 on every palette, light and dark), so a folder looks the
// same whichever palette the owner picked (M9.2).

export type GroupId = 'notes' | 'memory' | 'skills' | 'agents' | 'workflows' | 'projects' | 'other' | 'missing';

/** The filter buttons, in order. */
export const GROUPS: readonly GroupId[] = ['notes', 'memory', 'skills', 'agents', 'workflows', 'projects', 'other'];

const TOP: Record<string, GroupId> = {
  notes: 'notes',
  memory: 'memory',
  skills: 'skills',
  agents: 'agents',
  workflows: 'workflows',
  projects: 'projects',
};

/** The group of a vault path; links to notes that do not exist yet are "missing". */
export function groupOf(path: string, missing = false): GroupId {
  if (missing) return 'missing';
  const top = path.split('/', 1)[0]?.toLowerCase() ?? '';
  return path.includes('/') ? (TOP[top] ?? 'other') : 'other';
}

/** Shown until the owner picks other groups (round 9, G5): the owner's notes and what Eve learned. */
export const DEFAULT_SHOWN: readonly GroupId[] = ['notes', 'memory'];

const SHOWN_KEY = 'eve.brain.groups';

/** True once the owner picked groups in this browser: the page then shows exactly those. */
export function hasSavedShown(): boolean {
  try {
    return Array.isArray(JSON.parse(localStorage.getItem(SHOWN_KEY) ?? 'null'));
  } catch {
    return false;
  }
}

/** The groups to show while the owner has not picked any: the default ones, and "Khác" too
 * when the default ones are empty in this Brain. A vault imported from Obsidian or opened in
 * place keeps its notes at the top or in its own folders, which all count as "Khác": without
 * this its graph came up empty, "0 ghi chú" (QA3-005). */
export function defaultShown(counts: ReadonlyMap<GroupId, number>): Set<GroupId> {
  const shown = new Set(DEFAULT_SHOWN);
  if (DEFAULT_SHOWN.every((g) => (counts.get(g) ?? 0) === 0) && (counts.get('other') ?? 0) > 0) shown.add('other');
  return shown;
}

/** Groups the graph shows, remembered in this browser. */
export function loadShown(): Set<GroupId> {
  try {
    const raw = JSON.parse(localStorage.getItem(SHOWN_KEY) ?? 'null') as unknown;
    if (Array.isArray(raw)) {
      const known = new Set<string>(GROUPS);
      return new Set(raw.filter((x): x is GroupId => typeof x === 'string' && known.has(x)));
    }
  } catch {
    // storage blocked or broken: fall back to the default
  }
  return new Set(DEFAULT_SHOWN);
}

export function saveShown(shown: ReadonlySet<GroupId>): void {
  try {
    localStorage.setItem(SHOWN_KEY, JSON.stringify([...shown]));
  } catch {
    // private window: the choice lasts until the page is reloaded
  }
}

/** Colour hues, in the order folders get them (notes.css defines --cat-0 .. --cat-8). */
export const CATEGORY_COLORS = 9;

/** The folder a note is coloured by: its nearest parent ("notes/Mạng/VLAN.md" -> "notes/Mạng"). */
export function categoryOf(path: string): string {
  const cut = path.lastIndexOf('/');
  return cut > 0 ? path.slice(0, cut) : '';
}

/** A colour index per folder: the folders with the most notes get distinct colours first. */
export function categoryColors(paths: readonly string[]): Map<string, number> {
  const count = new Map<string, number>();
  for (const p of paths) {
    const c = categoryOf(p);
    count.set(c, (count.get(c) ?? 0) + 1);
  }
  const order = [...count.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  return new Map(order.map(([c], i) => [c, i % CATEGORY_COLORS]));
}
