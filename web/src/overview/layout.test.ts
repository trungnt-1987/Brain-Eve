// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import {
  DEFAULT_LAYOUT,
  DEFAULT_ROWS,
  hasHeights,
  move,
  normalize,
  normalizeParts,
  pinHeights,
  place,
  resize,
  sameLayout,
  update,
} from './layout';

describe('overview layout', () => {
  it('fills a missing or broken saved layout with the defaults', () => {
    expect(normalize(null)).toEqual(DEFAULT_LAYOUT);
    const saved = [
      { id: 'bots' as const, span: 24, hidden: true },
      { id: 'bots' as const, span: 8 },
      { id: 'weather' as never, span: 8 },
      { id: 'todo' as const, span: 5 }, // narrower than a quarter
    ];
    const result = normalize(saved);
    expect(result.map((c) => c.id)).toEqual(['bots', 'todo', 'reminders', 'system', 'notes']);
    expect(result[0]).toEqual({ id: 'bots', span: 24, hidden: true });
    expect(result[1]?.span).toBe(8); // bad size falls back to the default
  });

  it('reads a version 1 layout in 24ths and moves its first default to the new one', () => {
    const first = [
      { id: 'todo' as const, span: 7, hidden: false },
      { id: 'reminders' as const, span: 5, hidden: false },
      { id: 'bots' as const, span: 7, hidden: false },
      { id: 'system' as const, span: 5, hidden: false },
      { id: 'notes' as const, span: 12, hidden: false },
    ];
    expect(normalize(first, 1)).toEqual(DEFAULT_LAYOUT);
    // A layout the owner chose stays, in 24ths and without heights.
    const chosen = first.map((c) => (c.id === 'notes' ? { ...c, hidden: true, rows: 9 } : c));
    const result = normalize(chosen, 1);
    expect(result.map((c) => c.span)).toEqual([14, 10, 14, 10, 24]);
    expect(hasHeights(result)).toBe(false);
  });

  it('keeps heights in cells, all or nothing', () => {
    const result = normalize([
      { id: 'todo', span: 6, hidden: false, rows: 5 },
      { id: 'reminders', span: 9, hidden: false, rows: 2 }, // too short
      { id: 'bots', span: 25, hidden: false, rows: 41 }, // too wide, too tall
    ]);
    expect(result[0]).toEqual({ id: 'todo', span: 6, hidden: false, rows: 5 });
    // Once one card has a height, every card gets one.
    expect(result[1]).toEqual({ id: 'reminders', span: 9, hidden: false, rows: DEFAULT_ROWS });
    expect(result[2]).toEqual({ id: 'bots', span: 8, hidden: false, rows: DEFAULT_ROWS });
    expect(result.every((c) => c.rows !== undefined)).toBe(true);
  });

  it('resizes only the card being stretched, in whole columns and cells', () => {
    const pinned = pinHeights(normalize(null), { todo: 5, reminders: 4, bots: 7, system: 6, notes: 6 });
    expect(pinned.map((c) => c.rows)).toEqual([5, 4, 7, 6, 6]);
    const stretched = resize(pinned, 'bots', 10.4, 9.6);
    expect(stretched.find((c) => c.id === 'bots')).toEqual({ id: 'bots', span: 10, hidden: false, rows: 10 });
    // The other cards keep their sizes.
    expect(stretched.filter((c) => c.id !== 'bots')).toEqual(pinned.filter((c) => c.id !== 'bots'));
    expect(resize(pinned, 'bots', 1, 1).find((c) => c.id === 'bots')).toMatchObject({ span: 6, rows: 3 });
    expect(resize(pinned, 'bots', 99, 99).find((c) => c.id === 'bots')).toMatchObject({ span: 24, rows: 40 });
    expect(sameLayout(pinned, stretched)).toBe(false);
  });

  it('shows the greeting and the question box unless switched off', () => {
    expect(normalizeParts(null)).toEqual({ greeting: true, ask: true });
    expect(normalizeParts({ greeting: false })).toEqual({ greeting: false, ask: true });
  });

  it('moves, places and hides cards', () => {
    const base = normalize(null);
    expect(move(base, 'todo', -1)).toEqual(base);
    expect(
      move(base, 'todo', 1)
        .map((c) => c.id)
        .slice(0, 2),
    ).toEqual(['reminders', 'todo']);
    expect(place(base, 'notes', 'todo', false)[0]?.id).toBe('notes');
    expect(place(base, 'todo', 'bots', true).map((c) => c.id)).toEqual([
      'reminders',
      'bots',
      'todo',
      'system',
      'notes',
    ]);
    const hidden = update(base, 'system', { hidden: true });
    expect(hidden.find((c) => c.id === 'system')?.hidden).toBe(true);
    expect(sameLayout(base, hidden)).toBe(false);
    expect(sameLayout(base, normalize(null))).toBe(true);
  });
});
