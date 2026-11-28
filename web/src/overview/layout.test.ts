// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import {
  DEFAULT_LAYOUT,
  move,
  normalize,
  normalizeParts,
  place,
  resize,
  sameLayout,
  snapHeight,
  update,
} from './layout';

describe('overview layout', () => {
  it('fills a missing or broken saved layout with the defaults', () => {
    expect(normalize(null)).toEqual(DEFAULT_LAYOUT);
    const saved = [
      { id: 'bots' as const, span: 12 as const, hidden: true },
      { id: 'bots' as const, span: 4 as const },
      { id: 'weather' as never, span: 4 as const },
      { id: 'todo' as const, span: 2 as never },
    ];
    const result = normalize(saved);
    expect(result.map((c) => c.id)).toEqual(['bots', 'todo', 'reminders', 'system', 'notes']);
    expect(result[0]).toEqual({ id: 'bots', span: 12, hidden: true });
    expect(result[1]?.span).toBe(4); // bad size falls back to the default
  });

  it('keeps free widths and heights on 20 px marks, and drops broken ones', () => {
    const result = normalize([
      { id: 'todo', span: 3, hidden: false, height: 240 },
      { id: 'reminders', span: 9, hidden: false, height: 250 }, // off the 20 px marks
      { id: 'bots', span: 13 as never, hidden: false, height: 2000 }, // too wide, too tall
    ]);
    expect(result[0]).toEqual({
      id: 'todo',
      span: 3,
      hidden: false,
      height: 240,
    });
    expect(result[1]).toEqual({ id: 'reminders', span: 9, hidden: false });
    expect(result[2]).toEqual({ id: 'bots', span: 4, hidden: false });
  });

  it('snaps a resize to whole columns and 20 px marks', () => {
    expect(snapHeight(251)).toBe(260);
    expect(snapHeight(249)).toBe(240);
    expect(snapHeight(10)).toBe(120);
    expect(snapHeight(5000)).toBe(1200);
    const base = normalize(null);
    const wider = resize(base, 'bots', 6.4, 333);
    expect(wider.find((c) => c.id === 'bots')).toEqual({
      id: 'bots',
      span: 6,
      hidden: false,
      height: 340,
    });
    expect(resize(base, 'bots', 1, undefined).find((c) => c.id === 'bots')).toEqual({
      id: 'bots',
      span: 3,
      hidden: false,
    });
    // Back to automatic height: the field goes away, so the saved layout stays small.
    expect(update(wider, 'bots', { height: undefined }).find((c) => c.id === 'bots')).not.toHaveProperty('height');
    expect(sameLayout(base, wider)).toBe(false);
  });

  it('shows the greeting and the question box unless switched off', () => {
    expect(normalizeParts(null)).toEqual({ greeting: true, ask: true });
    expect(normalizeParts({ greeting: false })).toEqual({
      greeting: false,
      ask: true,
    });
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
