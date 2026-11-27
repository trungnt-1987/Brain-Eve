// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The friendly schedule of Eve's jobs (round 10, E4): "Mỗi [n] [phút, giờ, ngày, tuần, tháng]"
// with weekdays and a time, read back in words ("Thứ Hai đến Thứ Bảy, lúc 08:00"). It is turned
// into the schedule the server already knows: minutes and hours as an interval, days, weeks and
// months as a 5-field cron (Sunday = 0). A cron the editor cannot show stays under "Nâng cao".
import type { Job, ScheduleInput } from './api';

export type Unit = 'minute' | 'hour' | 'day' | 'week' | 'month';
export const UNITS: readonly Unit[] = ['minute', 'hour', 'day', 'week', 'month'];

export interface Friendly {
  unit: Unit;
  /** n of "Mỗi n phút / giờ / tháng"; days and weeks repeat every one. */
  every: number;
  /** "HH:MM" for days, weeks and months. */
  time: string;
  /** 0 = Sunday ... 6 = Saturday, for weeks. */
  weekdays: number[];
  /** Day of the month, 1..31, for months. */
  monthDay: number;
}

/** The workdays preset is Monday to Saturday (owner, round 10 E4: "Từ thứ 2 đến thứ 7"). */
export const WORKDAYS: readonly number[] = [1, 2, 3, 4, 5, 6];
export const ALL_DAYS: readonly number[] = [1, 2, 3, 4, 5, 6, 0];
/** Monday first, as on the calendars. */
export const WEEK_ORDER: readonly number[] = [1, 2, 3, 4, 5, 6, 0];

export const MIN_MINUTES = 5;
export const MAX_MINUTES = 60 * 24 * 31;

export const DEFAULT_FRIENDLY: Friendly = {
  unit: 'week',
  every: 1,
  time: '08:00',
  weekdays: [...WORKDAYS],
  monthDay: 1,
};

const pad = (n: number) => String(n).padStart(2, '0');

function clock(minute: number, hour: number): string {
  return `${pad(hour)}:${pad(minute)}`;
}

function hm(time: string): [number, number] {
  const [h = 8, m = 0] = time.split(':').map(Number);
  return [Math.min(23, Math.max(0, h)), Math.min(59, Math.max(0, m))];
}

/** A weekday list in cron form: "1-6", "1,3,5", "*" for all seven. */
export function weekdaysToCron(days: readonly number[]): string {
  const set = [...new Set(days.map((d) => (d === 7 ? 0 : d)))].filter((d) => d >= 0 && d <= 6).sort((a, b) => a - b);
  if (set.length === 0 || set.length === 7) return '*';
  const parts: string[] = [];
  let start = set[0] as number;
  let prev = start;
  for (const d of [...set.slice(1), -1]) {
    if (d === prev + 1) {
      prev = d;
      continue;
    }
    parts.push(start === prev ? String(start) : prev === start + 1 ? `${start},${prev}` : `${start}-${prev}`);
    start = d;
    prev = d;
  }
  return parts.join(',');
}

function parseWeekdays(field: string): number[] | null {
  if (field === '*') return [...ALL_DAYS];
  const out = new Set<number>();
  for (const part of field.split(',')) {
    const range = /^(\d)(?:-(\d))?$/.exec(part);
    if (!range) return null;
    const from = Number(range[1]);
    const to = range[2] === undefined ? from : Number(range[2]);
    if (from > 7 || to > 7 || to < from) return null;
    for (let d = from; d <= to; d += 1) out.add(d === 7 ? 0 : d);
  }
  return [...out];
}

const NUMBER = /^\d{1,2}$/;

/** The friendly form of a job's schedule, or null when only the cron box can show it. */
export function toFriendly(job: Pick<Job, 'schedule_kind' | 'cron' | 'interval_minutes'>): Friendly | null {
  if (job.schedule_kind === 'interval' && job.interval_minutes) {
    const minutes = job.interval_minutes;
    return minutes % 60 === 0
      ? { ...DEFAULT_FRIENDLY, unit: 'hour', every: minutes / 60 }
      : { ...DEFAULT_FRIENDLY, unit: 'minute', every: minutes };
  }
  if (job.schedule_kind !== 'cron' || !job.cron) return null;
  const fields = job.cron.trim().split(/\s+/);
  if (fields.length !== 5) return null;
  const [minute = '', hour = '', dom = '', month = '', dow = ''] = fields;
  if (!NUMBER.test(minute) || !NUMBER.test(hour) || Number(minute) > 59 || Number(hour) > 23) return null;
  const time = clock(Number(minute), Number(hour));
  if (dom === '*' && month === '*') {
    const weekdays = parseWeekdays(dow);
    if (!weekdays) return null;
    return weekdays.length === 7
      ? { ...DEFAULT_FRIENDLY, unit: 'day', time, weekdays }
      : { ...DEFAULT_FRIENDLY, unit: 'week', time, weekdays };
  }
  if (NUMBER.test(dom) && Number(dom) >= 1 && Number(dom) <= 31 && dow === '*') {
    const step = month === '*' ? 1 : /^\*\/(\d{1,2})$/.exec(month)?.[1];
    if (step === undefined || Number(step) < 1 || Number(step) > 12) return null;
    return { ...DEFAULT_FRIENDLY, unit: 'month', time, monthDay: Number(dom), every: Number(step) };
  }
  return null;
}

/** What the server stores for a friendly schedule. */
export function fromFriendly(f: Friendly): ScheduleInput {
  const [h, m] = hm(f.time);
  switch (f.unit) {
    case 'minute':
      return { kind: 'interval', interval_minutes: Math.round(f.every) };
    case 'hour':
      return { kind: 'interval', interval_minutes: Math.round(f.every) * 60 };
    case 'day':
      return { kind: 'cron', cron: `${m} ${h} * * *` };
    case 'week':
      return { kind: 'cron', cron: `${m} ${h} * * ${weekdaysToCron(f.weekdays)}` };
    default: {
      const day = Math.min(31, Math.max(1, Math.round(f.monthDay)));
      const step = Math.min(12, Math.max(1, Math.round(f.every)));
      return { kind: 'cron', cron: `${m} ${h} ${day} ${step === 1 ? '*' : `*/${step}`} *` };
    }
  }
}

/** Why the friendly form cannot be saved yet, as a key under tasks.schedule.invalid. */
export function friendlyProblem(f: Friendly): string | null {
  if (f.unit === 'minute' && !(f.every >= MIN_MINUTES && f.every <= MAX_MINUTES)) return 'minutes';
  if (f.unit === 'hour' && !(f.every >= 1 && f.every * 60 <= MAX_MINUTES)) return 'hours';
  if (f.unit === 'week' && f.weekdays.length === 0) return 'weekdays';
  if (f.unit === 'month' && !(f.every >= 1 && f.every <= 12)) return 'months';
  return null;
}

type Translate = (key: string, options?: Record<string, unknown>) => string;

function dayNames(t: Translate, days: readonly number[]): string {
  const ordered = WEEK_ORDER.filter((d) => days.includes(d));
  const name = (d: number) => t(`tasks.schedule.weekday.${d}`);
  if (ordered.length >= 3) {
    const first = WEEK_ORDER.indexOf(ordered[0] as number);
    const run = ordered.every((d, i) => WEEK_ORDER[first + i] === d);
    if (run) return t('tasks.schedule.range', { from: name(ordered[0] as number), to: name(ordered[ordered.length - 1] as number) });
  }
  return ordered.map(name).join(', ');
}

/** "Thứ Hai đến Thứ Bảy, lúc 08:00", "Mỗi 30 phút", "Ngày 15 hằng tháng, lúc 09:00". */
export function readback(f: Friendly, t: Translate, formatClock: (time: string) => string = (x) => x): string {
  const at = formatClock(f.time);
  switch (f.unit) {
    case 'minute':
      return t('tasks.schedule.read.minutes', { count: f.every });
    case 'hour':
      return t('tasks.schedule.read.hours', { count: f.every });
    case 'day':
      return t('tasks.schedule.read.daily', { time: at });
    case 'week':
      if (f.weekdays.length === 7) return t('tasks.schedule.read.daily', { time: at });
      return t('tasks.schedule.read.weekly', { days: dayNames(t, f.weekdays), time: at });
    default:
      return f.every === 1
        ? t('tasks.schedule.read.monthly', { day: f.monthDay, time: at })
        : t('tasks.schedule.read.everyMonths', { day: f.monthDay, count: f.every, time: at });
  }
}

/** The words for any job's schedule; a cron the editor cannot show is given as it is. */
export function describeJob(
  job: Pick<Job, 'schedule_kind' | 'cron' | 'interval_minutes' | 'run_at'>,
  t: Translate,
  formatClock?: (time: string) => string,
  formatWhen?: (iso: string) => string,
): string {
  if (job.schedule_kind === 'once')
    return t('tasks.schedule.read.once', { when: job.run_at && formatWhen ? formatWhen(job.run_at) : job.run_at ?? '' });
  const friendly = toFriendly(job);
  if (friendly) return readback(friendly, t, formatClock);
  return t('tasks.schedule.read.cron', { cron: job.cron ?? '' });
}
