// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import { DEFAULT_LAYOUT, move, nextSpan, normalize, place, sameLayout, update } from './layout';

describe('overview layout', () => {
  it('fills a missing or broken saved layout with the defaults', () => {
    expect(normalize(null)).toEqual(DEFAULT_LAYOUT);
    const saved = [
      { id: 'bots' as const, span: 12 as const, hidden: true },
      { id: 'bots' as const, span: 4 as const },
      { id: 'weather' as never, span: 4 as const },
      { id: 'todo' as const, span: 3 as never },
    ];
    const result = normalize(saved);
    expect(result.map((c) => c.id)).toEqual(['bots', 'todo', 'reminders', 'system', 'notes']);
    expect(result[0]).toEqual({ id: 'bots', span: 12, hidden: true });
    expect(result[1]?.span).toBe(4); // bad size falls back to the default
  });

  it('moves a saved copy of the first default to the current default', () => {
    const first = [
      { id: 'todo' as const, span: 7 as const, hidden: false },
      { id: 'reminders' as const, span: 5 as const, hidden: false },
      { id: 'bots' as const, span: 7 as const, hidden: false },
      { id: 'system' as const, span: 5 as const, hidden: false },
      { id: 'notes' as const, span: 12 as const, hidden: false },
    ];
    expect(normalize(first)).toEqual(DEFAULT_LAYOUT);
    // A layout the owner chose stays as it is.
    const chosen = first.map((c) => (c.id === 'notes' ? { ...c, hidden: true } : c));
    expect(normalize(chosen)).toEqual(chosen);
  });

  it('moves, places, resizes and hides cards', () => {
    const base = normalize(null);
    expect(move(base, 'todo', -1)).toEqual(base);
    expect(move(base, 'todo', 1).map((c) => c.id).slice(0, 2)).toEqual(['reminders', 'todo']);
    expect(place(base, 'notes', 'todo', false)[0]?.id).toBe('notes');
    expect(place(base, 'todo', 'bots', true).map((c) => c.id)).toEqual([
      'reminders',
      'bots',
      'todo',
      'system',
      'notes',
    ]);
    expect(nextSpan(12)).toBe(4);
    expect(nextSpan(7)).toBe(8);
    expect(nextSpan(4)).toBe(5);
    const hidden = update(base, 'system', { hidden: true });
    expect(hidden.find((c) => c.id === 'system')?.hidden).toBe(true);
    expect(sameLayout(base, hidden)).toBe(false);
    expect(sameLayout(base, normalize(null))).toBe(true);
  });
});
