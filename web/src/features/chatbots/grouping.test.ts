// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import type { InboxMessage } from './api';
import { dayLabel, placeMessages } from './grouping';

function msg(id: number, at: string, direction: InboxMessage['direction'] = 'in', sender = 'u1'): InboxMessage {
  return {
    id,
    direction,
    sender_id: sender,
    sender_name: sender,
    text: `m${id}`,
    kind: 'text',
    error: '',
    skip_reason: '',
    skip_label: '',
    pinned: false,
    at,
  };
}

const LABELS = { today: 'Hôm nay', yesterday: 'Hôm qua', english: false };

describe('placeMessages (Zalo-style runs, v0.1.22)', () => {
  it('starts a run on a new sender, a new day or a gap of more than 5 minutes', () => {
    const placed = placeMessages([
      msg(1, '2026-12-14T04:00:00Z'),
      msg(2, '2026-12-14T04:02:00Z'),
      msg(3, '2026-12-14T04:03:00Z', 'out'),
      msg(4, '2026-12-14T04:20:00Z', 'out'),
      msg(5, '2026-12-14T04:21:00Z', 'in', 'u2'),
      msg(6, '2026-12-15T04:21:00Z', 'in', 'u2'),
    ]);
    expect(placed.map((p) => [p.newDay, p.runStart, p.runEnd])).toEqual([
      [true, true, false],
      [false, false, true],
      [false, true, true],
      [false, true, true],
      [false, true, true],
      [true, true, true],
    ]);
  });

  it('keeps two group members apart even inside the same minute', () => {
    const placed = placeMessages([msg(1, '2026-12-14T04:00:00Z', 'in', 'a'), msg(2, '2026-12-14T04:00:10Z', 'in', 'b')]);
    expect(placed[1]?.runStart).toBe(true);
    expect(placed[0]?.runEnd).toBe(true);
  });
});

describe('dayLabel', () => {
  const now = new Date('2026-12-19T05:00:00Z');
  it('says today and yesterday in words', () => {
    expect(dayLabel('2026-12-19T03:00:00Z', LABELS, now)).toBe('Hôm nay');
    expect(dayLabel('2026-12-18T03:00:00Z', LABELS, now)).toBe('Hôm qua');
  });
  it('gives the short weekday and the date for older days', () => {
    expect(dayLabel('2026-12-14T03:00:00Z', LABELS, now)).toMatch(/^T2 14\/12\/2026$/);
    expect(dayLabel('2026-12-13T03:00:00Z', { ...LABELS, english: true }, now)).toMatch(/^Sun 13\/12\/2026$/);
  });
});
