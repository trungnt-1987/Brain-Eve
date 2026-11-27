// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { beforeAll, describe, expect, it } from 'vitest';

import i18n from '../../i18n';
import './i18n';
import { draftToSchedule } from './ScheduleEditor';
import {
  DEFAULT_FRIENDLY,
  describeJob,
  type Friendly,
  friendlyProblem,
  fromFriendly,
  readback,
  toFriendly,
  weekdaysToCron,
} from './schedule';

const tr = (key: string, options?: Record<string, unknown>) => i18n.t(key, options ?? {});
const cronJob = (cron: string) => ({ schedule_kind: 'cron' as const, cron, interval_minutes: null, run_at: null });

beforeAll(async () => {
  await i18n.changeLanguage('vi');
});

describe('friendly schedule (round 10, E4)', () => {
  it('starts on Monday to Saturday at 08:00, read back in words', () => {
    expect(fromFriendly(DEFAULT_FRIENDLY)).toEqual({ kind: 'cron', cron: '0 8 * * 1-6' });
    expect(readback(DEFAULT_FRIENDLY, tr)).toBe('Thứ Hai đến Thứ Bảy, lúc 08:00');
  });

  it('writes weekdays the short cron way', () => {
    expect(weekdaysToCron([1, 2, 3, 4, 5, 6])).toBe('1-6');
    expect(weekdaysToCron([5, 1, 3])).toBe('1,3,5');
    expect(weekdaysToCron([1, 2])).toBe('1,2');
    expect(weekdaysToCron([0, 6])).toBe('0,6');
    expect(weekdaysToCron([0, 1, 2, 3, 4, 5, 6])).toBe('*');
    expect(weekdaysToCron([7, 1])).toBe('0,1');
  });

  it('turns each unit into what the server keeps, and back', () => {
    const cases: [Partial<Friendly>, object][] = [
      [{ unit: 'minute', every: 30 }, { kind: 'interval', interval_minutes: 30 }],
      [{ unit: 'hour', every: 2 }, { kind: 'interval', interval_minutes: 120 }],
      [{ unit: 'day', time: '07:30' }, { kind: 'cron', cron: '30 7 * * *' }],
      [{ unit: 'week', weekdays: [1, 3, 5], time: '17:00' }, { kind: 'cron', cron: '0 17 * * 1,3,5' }],
      [{ unit: 'month', every: 1, monthDay: 15, time: '09:00' }, { kind: 'cron', cron: '0 9 15 * *' }],
      [{ unit: 'month', every: 3, monthDay: 1, time: '09:00' }, { kind: 'cron', cron: '0 9 1 */3 *' }],
    ];
    for (const [patch, schedule] of cases) {
      const f = { ...DEFAULT_FRIENDLY, ...patch };
      expect(fromFriendly(f)).toEqual(schedule);
      const stored = schedule as { kind: string; cron?: string; interval_minutes?: number };
      const back = toFriendly({
        schedule_kind: stored.kind as 'cron' | 'interval',
        cron: stored.cron ?? null,
        interval_minutes: stored.interval_minutes ?? null,
      });
      expect(back && fromFriendly(back)).toEqual(schedule);
    }
  });

  it('leaves a cron it cannot show to "Nâng cao"', () => {
    expect(toFriendly(cronJob('*/15 8-17 * * 1-5'))).toBeNull();
    expect(toFriendly(cronJob('0 8 1 * 1'))).toBeNull();
    expect(toFriendly(cronJob('0 8 * *'))).toBeNull();
    expect(describeJob(cronJob('*/15 8-17 * * 1-5'), tr)).toBe('Theo cron: */15 8-17 * * 1-5');
  });

  it('reads stored jobs back', () => {
    expect(describeJob(cronJob('0 8 * * 1'), tr)).toBe('Thứ Hai, lúc 08:00');
    expect(describeJob(cronJob('0 8 * * 0,6'), tr)).toBe('Thứ Bảy, Chủ Nhật, lúc 08:00');
    expect(describeJob(cronJob('0 6 * * *'), tr)).toBe('Hằng ngày, lúc 06:00');
    expect(describeJob(cronJob('0 9 15 * *'), tr)).toBe('Ngày 15 hằng tháng, lúc 09:00');
    expect(describeJob({ schedule_kind: 'interval', cron: null, interval_minutes: 90, run_at: null }, tr)).toBe('Mỗi 90 phút');
    expect(describeJob({ schedule_kind: 'interval', cron: null, interval_minutes: 120, run_at: null }, tr)).toBe('Mỗi 2 giờ');
    expect(
      describeJob({ schedule_kind: 'once', cron: null, interval_minutes: null, run_at: '2026-12-01T01:00:00Z' }, tr, undefined, () => '01/12/2026 08:00'),
    ).toBe('Một lần, 01/12/2026 08:00');
  });

  it('says what is missing before sending', () => {
    expect(friendlyProblem({ ...DEFAULT_FRIENDLY, unit: 'minute', every: 2 })).toBe('minutes');
    expect(friendlyProblem({ ...DEFAULT_FRIENDLY, unit: 'hour', every: 0 })).toBe('hours');
    expect(friendlyProblem({ ...DEFAULT_FRIENDLY, weekdays: [] })).toBe('weekdays');
    expect(friendlyProblem({ ...DEFAULT_FRIENDLY, unit: 'month', every: 13 })).toBe('months');
    expect(friendlyProblem(DEFAULT_FRIENDLY)).toBeNull();
    const draft = { mode: 'repeat' as const, runAt: '', friendly: DEFAULT_FRIENDLY, advanced: false, cron: '' };
    expect(draftToSchedule({ ...draft, mode: 'once' })).toEqual({ problem: 'once' });
    expect(draftToSchedule({ ...draft, advanced: true, cron: '  ' })).toEqual({ problem: 'cron' });
    expect(draftToSchedule({ ...draft, advanced: true, cron: ' 0 7 * * 1 ' })).toEqual({ schedule: { kind: 'cron', cron: '0 7 * * 1' } });
    expect(i18n.exists('tasks.schedule.invalid.once')).toBe(true);
    expect(i18n.exists('tasks.schedule.invalid.cron')).toBe(true);
  });
});
