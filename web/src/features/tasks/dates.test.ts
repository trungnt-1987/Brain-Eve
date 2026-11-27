// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import type { Card } from './api';
import {
  addDays,
  allDayIso,
  cardDay,
  clockOf,
  dayKey,
  isOverdue,
  localToIso,
  matchesFilter,
  monthGrid,
  nextMonday,
  shiftMonth,
  TIME_STEPS,
} from './dates';

const VN = 'Asia/Ho_Chi_Minh';

function card(patch: Partial<Card>): Card {
  return {
    id: 'k',
    title: 'x',
    description: '',
    column: 'todo',
    position: 0,
    priority: 'normal',
    labels: [],
    due_at: null,
    source: 'web',
    version: 1,
    completed_at: null,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
    ...patch,
  };
}

describe('task dates (round 10)', () => {
  it('reads days and clocks in the chosen zone', () => {
    // 20:00 UTC on 26/11 is already 27/11 in Viet Nam.
    expect(dayKey('2026-11-26T20:00:00Z', VN)).toBe('2026-11-27');
    expect(dayKey('2026-11-26T20:00:00Z', 'UTC')).toBe('2026-11-26');
    expect(clockOf('2026-11-26T20:30:00Z', VN)).toBe('03:30');
  });

  it('turns a wall clock into an instant, also across summer time', () => {
    expect(localToIso('2026-11-27', '08:00', VN)).toBe('2026-11-27T01:00:00.000Z');
    expect(localToIso('2026-07-01', '08:00', 'Europe/Berlin')).toBe('2026-07-01T06:00:00.000Z');
    expect(localToIso('2026-12-01', '08:00', 'Europe/Berlin')).toBe('2026-12-01T07:00:00.000Z');
  });

  it('keeps a day without a time on its calendar day in every zone', () => {
    const allDay = card({ due_at: allDayIso('2026-11-27'), due_all_day: true });
    expect(cardDay(allDay, VN)).toBe('2026-11-27');
    expect(cardDay(allDay, 'America/New_York')).toBe('2026-11-27');
    const timed = card({ due_at: '2026-11-26T20:00:00Z' });
    expect(cardDay(timed, VN)).toBe('2026-11-27');
  });

  it('is overdue only from the next day for a day without a time', () => {
    const now = new Date('2026-11-27T10:00:00Z'); // 17:00 in Viet Nam
    expect(isOverdue(card({ due_at: allDayIso('2026-11-27'), due_all_day: true }), now, VN)).toBe(false);
    expect(isOverdue(card({ due_at: allDayIso('2026-11-26'), due_all_day: true }), now, VN)).toBe(true);
    expect(isOverdue(card({ due_at: '2026-11-27T09:00:00Z' }), now, VN)).toBe(true);
    expect(isOverdue(card({ due_at: '2026-11-26T00:00:00Z', column: 'done' }), now, VN)).toBe(false);
  });

  it('sorts cards into the filter chips', () => {
    const now = new Date('2026-11-27T03:00:00Z');
    const today = card({ due_at: allDayIso('2026-11-27'), due_all_day: true });
    const soon = card({ due_at: allDayIso('2026-12-03'), due_all_day: true });
    const far = card({ due_at: allDayIso('2026-12-20'), due_all_day: true });
    const none = card({});
    const done = card({ column: 'done', due_at: allDayIso('2026-11-27'), due_all_day: true });
    expect(matchesFilter(today, 'today', now, VN)).toBe(true);
    expect(matchesFilter(done, 'today', now, VN)).toBe(false);
    expect(matchesFilter(soon, 'upcoming', now, VN)).toBe(true);
    expect(matchesFilter(far, 'upcoming', now, VN)).toBe(false);
    expect(matchesFilter(none, 'nodate', now, VN)).toBe(true);
    expect(matchesFilter(done, 'done', now, VN)).toBe(true);
    expect(matchesFilter(far, 'all', now, VN)).toBe(true);
  });

  it('lays a month out from Monday', () => {
    const november = monthGrid(2026, 11); // 1/11/2026 is a Sunday
    expect(november[0]?.[0]).toBe('2026-10-26');
    expect(november[0]?.[6]).toBe('2026-11-01');
    expect(november[november.length - 1]?.[6]).toBe('2026-12-06');
    expect(november).toHaveLength(6);
    expect(monthGrid(2027, 2)).toHaveLength(4); // February 2027 starts on a Monday
    expect(shiftMonth(2026, 12, 1)).toEqual({ year: 2027, month: 1 });
    expect(shiftMonth(2026, 1, -1)).toEqual({ year: 2025, month: 12 });
  });

  it('gives the quick days of the due picker', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01');
    expect(nextMonday('2026-11-27')).toBe('2026-11-30'); // Friday
    expect(nextMonday('2026-11-30')).toBe('2026-12-07'); // Monday: the one after
    expect(nextMonday('2026-11-29')).toBe('2026-11-30'); // Sunday
    expect(TIME_STEPS).toHaveLength(48);
    expect(TIME_STEPS[17]).toBe('08:30');
  });
});
