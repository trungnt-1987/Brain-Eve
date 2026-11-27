// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Unsaved text kept in this browser (round 9, N1): a closed tab, a lost connection or a stray
// "back" swipe does not lose words typed since the last save. A draft is offered again only
// when the note on the server is still the version it was written on; if the note changed
// since (Eve or another device edited it), the server copy wins and the draft is dropped.

const KEY = 'eve.brain.draft.';
/** Drafts older than this are dropped when read. */
const MAX_AGE_MS = 14 * 24 * 3600 * 1000;

export interface Draft {
  /** content_hash of the note the draft started from ("" for a note not saved yet). */
  base: string;
  body: string;
  at: number;
}

const keyOf = (brain: string, path: string) => `${KEY}${brain}:${path}`;

export function loadDraft(brain: string, path: string, base: string): Draft | null {
  try {
    const raw = JSON.parse(localStorage.getItem(keyOf(brain, path)) ?? 'null') as Partial<Draft> | null;
    if (!raw || typeof raw.body !== 'string' || typeof raw.base !== 'string' || typeof raw.at !== 'number') return null;
    if (raw.base !== base || Date.now() - raw.at > MAX_AGE_MS) {
      localStorage.removeItem(keyOf(brain, path));
      return null;
    }
    return { base: raw.base, body: raw.body, at: raw.at };
  } catch {
    return null;
  }
}

/** Keep the words typed so far; the time is taken here, when they are written down. */
export function saveDraft(brain: string, path: string, draft: Omit<Draft, 'at'>): void {
  try {
    localStorage.setItem(keyOf(brain, path), JSON.stringify({ ...draft, at: Date.now() }));
  } catch {
    // storage full or blocked: the autosave to the server still runs
  }
}

export function dropDraft(brain: string, path: string): void {
  try {
    localStorage.removeItem(keyOf(brain, path));
  } catch {
    // nothing to do
  }
}

/**
 * Signing out on a shared browser: remove the Second Brain text and note names this browser
 * kept (unsaved drafts and graph positions, which list every note path). Display choices such
 * as the shown groups stay.
 */
export function forgetBrainData(): void {
  try {
    const keys: string[] = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key?.startsWith(KEY) || key?.startsWith('eve.brain.pos.')) keys.push(key);
    }
    for (const key of keys) localStorage.removeItem(key);
  } catch {
    // storage blocked: nothing was kept either
  }
}
